package controllers

import (
	"context"
	"fmt"
	"reflect"
	"strings"
	"time"

	rulerV1 "ruler-manifest-controller/api/v1"
	"ruler-manifest-controller/internal/ruler"

	"github.com/go-logr/logr"
	"github.com/prometheus/common/model"
	"golang.org/x/xerrors"
	coreV1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	"k8s.io/apimachinery/pkg/api/meta"
	metaV1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"k8s.io/client-go/tools/record"
	"k8s.io/client-go/util/retry"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/controller"
	"sigs.k8s.io/controller-runtime/pkg/controller/controllerutil"
	"sigs.k8s.io/controller-runtime/pkg/predicate"
	"sigs.k8s.io/yaml"
)

const (
	finalizerName = "ruler-manifest.kaidotio.github.io/finalizer"
	rulerPortName = "http"
)

type RuleSetReconciler struct {
	client.Client
	Log       logr.Logger
	Scheme    *runtime.Scheme
	Recorder  record.EventRecorder
	APIReader client.Reader
}

func (r *RuleSetReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
	logger := r.Log.WithValues("ruleset", req.NamespacedName)

	var ruleSet rulerV1.RuleSet
	if err := r.Get(ctx, req.NamespacedName, &ruleSet); err != nil {
		return ctrl.Result{}, client.IgnoreNotFound(err)
	}

	// "_" appears in neither a Kubernetes namespace nor a RuleSet name (RFC 1123), so the pair maps to one ruler namespace
	rulerNamespace := fmt.Sprintf("%s_%s", ruleSet.Namespace, ruleSet.Name)

	if !ruleSet.DeletionTimestamp.IsZero() {
		if controllerutil.ContainsFinalizer(&ruleSet, finalizerName) {
			rulerClient, err := r.newRulerClient(ctx, &ruleSet)
			if err != nil && !apierrors.IsNotFound(err) {
				return ctrl.Result{}, err
			}
			if rulerClient != nil {
				remoteGroups, err := rulerClient.GetRuleGroups(ctx, rulerNamespace)
				if err != nil {
					return ctrl.Result{}, err
				}
				for _, group := range remoteGroups {
					name, _ := group["name"].(string)
					if err := rulerClient.DeleteRuleGroup(ctx, rulerNamespace, name); err != nil {
						return ctrl.Result{}, err
					}
				}
				r.Recorder.Event(&ruleSet, coreV1.EventTypeNormal, "Deleted", "Rule groups deleted from ruler")
			}

			if err := retry.RetryOnConflict(retry.DefaultRetry, func() error {
				latest := &rulerV1.RuleSet{}
				if err := r.APIReader.Get(ctx, client.ObjectKeyFromObject(&ruleSet), latest); err != nil {
					return client.IgnoreNotFound(err)
				}
				if !controllerutil.RemoveFinalizer(latest, finalizerName) {
					return nil
				}
				return r.Update(ctx, latest)
			}); err != nil {
				return ctrl.Result{}, err
			}
		}
		return ctrl.Result{}, nil
	}

	if !controllerutil.ContainsFinalizer(&ruleSet, finalizerName) {
		if err := retry.RetryOnConflict(retry.DefaultRetry, func() error {
			latest := &rulerV1.RuleSet{}
			if err := r.APIReader.Get(ctx, client.ObjectKeyFromObject(&ruleSet), latest); err != nil {
				return err
			}
			if !controllerutil.AddFinalizer(latest, finalizerName) {
				return nil
			}
			return r.Update(ctx, latest)
		}); err != nil {
			return ctrl.Result{}, err
		}
		return ctrl.Result{Requeue: true}, nil
	}

	desiredGroups, err := r.resolveRuleGroups(ctx, &ruleSet)
	if err != nil {
		r.updateReadyCondition(ctx, logger, &ruleSet, "ResolveFailed", err)
		return ctrl.Result{RequeueAfter: time.Minute}, nil
	}

	rulerClient, err := r.newRulerClient(ctx, &ruleSet)
	if err != nil {
		r.updateReadyCondition(ctx, logger, &ruleSet, "EndpointResolveFailed", err)
		return ctrl.Result{RequeueAfter: time.Minute}, nil
	}

	remoteGroups, err := rulerClient.GetRuleGroups(ctx, rulerNamespace)
	if err != nil {
		r.updateReadyCondition(ctx, logger, &ruleSet, "SyncFailed", err)
		return ctrl.Result{RequeueAfter: time.Minute}, nil
	}

	remoteGroupsByName := make(map[string]ruler.RuleGroup, len(remoteGroups))
	for _, group := range remoteGroups {
		name, _ := group["name"].(string)
		remoteGroupsByName[name] = group
	}

	changed := false
	desiredNames := make(map[string]struct{}, len(desiredGroups))
	for _, group := range desiredGroups {
		name := group["name"].(string)
		desiredNames[name] = struct{}{}
		if reflect.DeepEqual(group, remoteGroupsByName[name]) {
			continue
		}
		if err := rulerClient.SetRuleGroup(ctx, rulerNamespace, group); err != nil {
			r.updateReadyCondition(ctx, logger, &ruleSet, "SyncFailed", xerrors.Errorf("failed to set rule group %s: %w", name, err))
			return ctrl.Result{RequeueAfter: time.Minute}, nil
		}
		changed = true
	}

	// Removed only after every desired group is set, so a rejected group never takes the rest of the rule set down with it
	for name := range remoteGroupsByName {
		if _, ok := desiredNames[name]; ok {
			continue
		}
		if err := rulerClient.DeleteRuleGroup(ctx, rulerNamespace, name); err != nil {
			r.updateReadyCondition(ctx, logger, &ruleSet, "SyncFailed", xerrors.Errorf("failed to delete rule group %s: %w", name, err))
			return ctrl.Result{RequeueAfter: time.Minute}, nil
		}
		changed = true
	}

	now := metaV1.Now()
	ruleSet.Status.Namespace = rulerNamespace
	ruleSet.Status.LastSyncedAt = &now
	meta.SetStatusCondition(&ruleSet.Status.Conditions, metaV1.Condition{
		Type:               "Ready",
		Status:             metaV1.ConditionTrue,
		ObservedGeneration: ruleSet.Generation,
		Reason:             "Synced",
		Message:            "Rule groups synced to ruler",
	})

	if err := retry.RetryOnConflict(retry.DefaultRetry, func() error {
		latest := &rulerV1.RuleSet{}
		if err := r.APIReader.Get(ctx, client.ObjectKeyFromObject(&ruleSet), latest); err != nil {
			return err
		}
		latest.Status.Namespace = ruleSet.Status.Namespace
		latest.Status.LastSyncedAt = ruleSet.Status.LastSyncedAt
		latest.Status.Conditions = ruleSet.Status.Conditions
		return r.Status().Update(ctx, latest)
	}); err != nil {
		return ctrl.Result{}, err
	}

	if changed {
		r.Recorder.Event(&ruleSet, coreV1.EventTypeNormal, "Synced", "Rule groups synced to ruler")
	}

	return ctrl.Result{RequeueAfter: time.Minute}, nil
}

func (r *RuleSetReconciler) updateReadyCondition(ctx context.Context, logger logr.Logger, ruleSet *rulerV1.RuleSet, reason string, err error) {
	meta.SetStatusCondition(&ruleSet.Status.Conditions, metaV1.Condition{
		Type:               "Ready",
		Status:             metaV1.ConditionFalse,
		ObservedGeneration: ruleSet.Generation,
		Reason:             reason,
		Message:            err.Error(),
	})
	if statusErr := retry.RetryOnConflict(retry.DefaultRetry, func() error {
		latest := &rulerV1.RuleSet{}
		if err := r.APIReader.Get(ctx, client.ObjectKeyFromObject(ruleSet), latest); err != nil {
			return err
		}
		latest.Status.Conditions = ruleSet.Status.Conditions
		return r.Status().Update(ctx, latest)
	}); statusErr != nil {
		logger.Error(statusErr, "failed to update status")
	}
}

func (r *RuleSetReconciler) newRulerClient(ctx context.Context, ruleSet *rulerV1.RuleSet) (*ruler.Client, error) {
	ref := ruleSet.Spec.RulerServiceRef

	var service coreV1.Service
	if err := r.Get(ctx, types.NamespacedName{Name: ref.Name, Namespace: ref.Namespace}, &service); err != nil {
		return nil, xerrors.Errorf("failed to get service %s/%s: %w", ref.Namespace, ref.Name, err)
	}

	for _, port := range service.Spec.Ports {
		if port.Name == rulerPortName {
			return ruler.NewClient(fmt.Sprintf("http://%s.%s.svc.cluster.local:%d", ref.Name, ref.Namespace, port.Port), ruleSet.Spec.Type)
		}
	}

	return nil, xerrors.Errorf("service %s/%s has no port named %s", ref.Namespace, ref.Name, rulerPortName)
}

func (r *RuleSetReconciler) resolveRuleGroups(ctx context.Context, ruleSet *rulerV1.RuleSet) ([]ruler.RuleGroup, error) {
	ref := ruleSet.Spec.ConfigMapRef

	var configMap coreV1.ConfigMap
	if err := r.Get(ctx, types.NamespacedName{Name: ref.Name, Namespace: ruleSet.Namespace}, &configMap); err != nil {
		return nil, xerrors.Errorf("failed to get configmap %s: %w", ref.Name, err)
	}
	data, ok := configMap.Data[ref.Key]
	if !ok {
		return nil, xerrors.Errorf("configmap %s has no key %s", ref.Name, ref.Key)
	}

	var ruleFile struct {
		Groups []ruler.RuleGroup `json:"groups"`
	}
	if err := yaml.UnmarshalStrict([]byte(data), &ruleFile); err != nil {
		return nil, xerrors.Errorf("failed to parse rule file: %w", err)
	}

	names := make(map[string]struct{}, len(ruleFile.Groups))
	for _, group := range ruleFile.Groups {
		name, _ := group["name"].(string)
		if name == "" {
			return nil, xerrors.New("rule group without name")
		}
		if strings.Contains(name, "/") {
			return nil, xerrors.Errorf("rule group name %s contains /", name)
		}
		if _, ok := names[name]; ok {
			return nil, xerrors.Errorf("duplicate rule group name %s", name)
		}
		names[name] = struct{}{}

		// The rulers serve durations back in model.Duration form and omit zero ones (https://github.com/prometheus/prometheus/blob/main/model/rulefmt/rulefmt.go)
		fieldsList := []map[string]interface{}{group}
		rules, _ := group["rules"].([]interface{})
		for _, rule := range rules {
			if fields, ok := rule.(map[string]interface{}); ok {
				fieldsList = append(fieldsList, fields)
			}
		}
		for _, fields := range fieldsList {
			for _, key := range []string{"interval", "for", "keep_firing_for"} {
				value, _ := fields[key].(string)
				duration, err := model.ParseDuration(value)
				if err != nil {
					continue
				}
				if duration == 0 {
					delete(fields, key)
				} else {
					fields[key] = duration.String()
				}
			}
		}
	}

	return ruleFile.Groups, nil
}

func (r *RuleSetReconciler) SetupWithManager(mgr ctrl.Manager) error {
	r.APIReader = mgr.GetAPIReader()

	return ctrl.NewControllerManagedBy(mgr).
		For(&rulerV1.RuleSet{}).
		WithEventFilter(predicate.GenerationChangedPredicate{}).
		WithOptions(controller.Options{MaxConcurrentReconciles: 1}).
		Complete(r)
}

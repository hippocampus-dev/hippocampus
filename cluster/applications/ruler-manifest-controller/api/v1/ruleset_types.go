package v1

import (
	coreV1 "k8s.io/api/core/v1"
	metaV1 "k8s.io/apimachinery/pkg/apis/meta/v1"
)

// RuleSetSpec defines the desired state of RuleSet
type RuleSetSpec struct {
	// RulerServiceRef is a reference to the ruler Service to sync rule groups to
	// +kubebuilder:validation:XValidation:rule="self == oldSelf",message="rulerServiceRef is immutable"
	RulerServiceRef coreV1.ObjectReference `json:"rulerServiceRef"`
	// Type selects the ruler configuration API of the referenced Service
	// +kubebuilder:validation:Enum=mimir;loki
	// +kubebuilder:validation:XValidation:rule="self == oldSelf",message="type is immutable"
	Type string `json:"type"`
	// ConfigMapRef is a reference to a ConfigMap containing a Prometheus rule file
	ConfigMapRef coreV1.ConfigMapKeySelector `json:"configMapRef"`
}

// RuleSetStatus defines the observed state of RuleSet
type RuleSetStatus struct {
	// Namespace is the ruler namespace holding the rule groups
	// +optional
	Namespace string `json:"namespace,omitempty"`
	// LastSyncedAt is the last time the rule groups were synced to the ruler
	// +optional
	LastSyncedAt *metaV1.Time `json:"lastSyncedAt,omitempty"`
	// Conditions represent the latest available observations of the rule set's state
	// +optional
	Conditions []metaV1.Condition `json:"conditions,omitempty"`
}

// +kubebuilder:object:root=true
// +kubebuilder:subresource:status
// +kubebuilder:printcolumn:name="Type",type=string,JSONPath=`.spec.type`
// +kubebuilder:printcolumn:name="Namespace",type=string,JSONPath=`.status.namespace`
// +kubebuilder:printcolumn:name="LastSynced",type=date,JSONPath=`.status.lastSyncedAt`

// RuleSet is the Schema for the rulesets API
type RuleSet struct {
	metaV1.TypeMeta   `json:",inline"`
	metaV1.ObjectMeta `json:"metadata,omitempty"`

	Spec   RuleSetSpec   `json:"spec,omitempty"`
	Status RuleSetStatus `json:"status,omitempty"`
}

// +kubebuilder:object:root=true

// RuleSetList contains a list of RuleSet
type RuleSetList struct {
	metaV1.TypeMeta `json:",inline"`
	metaV1.ListMeta `json:"metadata,omitempty"`
	Items           []RuleSet `json:"items"`
}

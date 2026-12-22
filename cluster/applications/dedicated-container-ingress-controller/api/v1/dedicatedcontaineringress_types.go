package v1

import (
	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
)

// DedicatedContainerIngressSpec defines the desired state of DedicatedContainerIngress
type DedicatedContainerIngressSpec struct {
	// Host is the hostname that triggers dedicated container provisioning
	// +kubebuilder:validation:XValidation:rule="self == oldSelf",message="host is immutable"
	Host string `json:"host"`
	// Template describes the pod template for creating dedicated containers
	Template PodTemplateSpec `json:"template"`
}

// PodTemplateSpec describes the data a pod should have when created from a template
type PodTemplateSpec struct {
	// Standard object's metadata.
	// More info: https://git.k8s.io/community/contributors/devel/sig-architecture/api-conventions.md#metadata
	// +kubebuilder:pruning:PreserveUnknownFields
	metav1.ObjectMeta `json:"metadata,omitempty"`
	// Specification of the desired behavior of the pod.
	// +optional
	Spec corev1.PodSpec `json:"spec,omitempty"`
}

// DedicatedContainerIngressStatus defines the observed state of DedicatedContainerIngress
type DedicatedContainerIngressStatus struct{}

// +kubebuilder:object:root=true
// +kubebuilder:subresource:status

// DedicatedContainerIngress is the schema for the dedicatedcontaineringresses API
type DedicatedContainerIngress struct {
	metav1.TypeMeta   `json:",inline"`
	metav1.ObjectMeta `json:"metadata,omitempty"`

	Spec   DedicatedContainerIngressSpec   `json:"spec,omitempty"`
	Status DedicatedContainerIngressStatus `json:"status,omitempty"`
}

// +kubebuilder:object:root=true

// DedicatedContainerIngressList contains a list of DedicatedContainerIngress
type DedicatedContainerIngressList struct {
	metav1.TypeMeta `json:",inline"`
	metav1.ListMeta `json:"metadata,omitempty"`
	Items           []DedicatedContainerIngress `json:"items"`
}

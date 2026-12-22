#include "vmlinux.h"
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_core_read.h>
#include <bpf/bpf_tracing.h>

#define MAX_ENTRIES 10240
#define SKB_DST_PTRMASK ~1UL

SEC(".maps") struct {
    __uint(type, BPF_MAP_TYPE_LRU_HASH);
    __uint(max_entries, MAX_ENTRIES);
    __type(key, u64);
    __type(value, u64);
} outbound_bytes_total;

static __always_inline int count(struct sock *sk, struct sk_buff *skb) {
    // https://github.com/torvalds/linux/blob/v6.6/net/ipv4/ip_forward.c#L162-L164
    if (!sk) {
        return 0;
    }

    // https://github.com/torvalds/linux/blob/v6.6/include/net/sock.h#L2816-L2819
    if ((1 << BPF_CORE_READ(sk, __sk_common.skc_state)) & ((1 << TCP_TIME_WAIT) | (1 << TCP_NEW_SYN_RECV))) {
        return 0;
    }

    struct dst_entry *dst = (struct dst_entry *)(BPF_CORE_READ(skb, _skb_refdst) & SKB_DST_PTRMASK);
    if (BPF_CORE_READ(dst, dev, flags) & IFF_LOOPBACK) {
        return 0;
    }

    struct cgroup *cgrp = BPF_CORE_READ(sk, sk_cgrp_data.cgroup);
    // https://github.com/torvalds/linux/blob/v6.6/kernel/cgroup/cgroup.c#L5911
    if (!(BPF_CORE_READ(cgrp, self.flags) & CSS_ONLINE)) {
        return 0;
    }

    u64 cgroup_id = BPF_CORE_READ(cgrp, kn, id);
    u64 *bytes = bpf_map_lookup_elem(&outbound_bytes_total, &cgroup_id);
    if (!bytes) {
        u64 zero = 0;
        bpf_map_update_elem(&outbound_bytes_total, &cgroup_id, &zero, BPF_NOEXIST);
        bytes = bpf_map_lookup_elem(&outbound_bytes_total, &cgroup_id);
        if (!bytes) {
            return 0;
        }
    }
    __sync_fetch_and_add(bytes, BPF_CORE_READ(skb, len));

    return 0;
}

SEC("fentry/ip_output") int BPF_PROG(ip_output, struct net *net, struct sock *sk, struct sk_buff *skb) {
    return count(sk, skb);
}

SEC("fentry/ip6_output") int BPF_PROG(ip6_output, struct net *net, struct sock *sk, struct sk_buff *skb) {
    return count(sk, skb);
}

SEC("tp_btf/cgroup_rmdir") int BPF_PROG(cgroup_rmdir, struct cgroup *cgrp, const char *path) {
    u64 cgroup_id = BPF_CORE_READ(cgrp, kn, id);
    bpf_map_delete_elem(&outbound_bytes_total, &cgroup_id);
    return 0;
}

char LICENSE[] SEC("license") = "GPL";

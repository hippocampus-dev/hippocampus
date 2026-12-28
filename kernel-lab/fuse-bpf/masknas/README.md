# masknas

<!-- TOC -->
* [masknas](#masknas)
  * [Requirements](#requirements)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

masknas is a fuse-bpf NAS that masks PII in file contents on read while keeping every non-target read on the in-kernel ext4 backing path.

## Requirements

- The fuse-bpf VM from `../experiment.sh`, with `pahole` on the build host
- ~8 GB free disk in the VM: `qemu-img resize ../../.build/fuse-bpf/images/rootfs.qcow2 +16G`

## Usage

```sh
$ sudo ./target/release/masknas --backing-directory /srv/nas-backing --mount-directory /srv/nas --sensitive-suffix .csv --sensitive-suffix .txt
```

Every flag defaults to the value shown above.
`--sensitive-suffix` takes at most 8 values of at most 8 bytes each, matched case-sensitively against the end of the file name.
Email addresses, card numbers and phone numbers are masked with `*`.

## Development

```sh
$ ../experiment.sh build && ../experiment.sh rootfs && ../experiment.sh run
$ scp -P 2222 -i ../../.build/fuse-bpf/id_ed25519 -r . debian@localhost:masknas
$ ssh -p 2222 -i ../../.build/fuse-bpf/id_ed25519 debian@localhost
$ cd masknas
$ ./run-nas.sh up
$ ./run-nas.sh down
```

`./run-nas.sh build` recompiles alone once a prior `up` has provisioned the VM.

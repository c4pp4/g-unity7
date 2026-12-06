# Building locally

Rootless podman is enough. The container image is built on the first run.

```sh
scripts/run-local.sh scripts/build-source.sh libunity
scripts/run-local.sh --root scripts/test-build.sh libunity
```

`OVERLAY_DIR` points to the overlay checkout (default: `../gentoo-unity7`).
The result is in `build/<series>/<package>/`: `out/` holds the source package,
`review/` the review, and `result.env` the version and fingerprint. The
unpacked source trees are removed when the build succeeds and kept when it
fails. While they exist, Firefox and Thunderbird need about 17 GB.

To build on another disk, set `BUILD_DIR` or make `build` a symlink;
`run-local.sh` mounts either one in the container. The container's `/tmp` is
a tmpfs, so temporary files, such as the two source trees that `debdiff`
unpacks for the review, stay in memory.

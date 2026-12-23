# Kodaq Packages

ARM64 packages for the Kodaq Android app, built and tested by GitHub Actions.

## Use

```
kodaq update                 # refresh the signed catalog
kodaq list [--installed]
kodaq search NAME
kodaq install python lua
kodaq upgrade
kodaq uninstall lua
```

You can also browse and install packages from the libraries screen inside the app.

## Repository layout

- `pacotes/NAME.yml`: one recipe per package (source, version, build dependencies, test).
- `scripts/versions.py`: finds new versions; only changed packages are rebuilt.
- `scripts/build.py`: builds one package.
- `scripts/merge.py`: merges results into the catalog, with descriptions and logos.
- `scripts/test.py`: runs each recipe test on an AOSP ARM64 system.
- `kpm/`: the `kodaq` client.

To add a package, create a new recipe and push.

## Security

The catalog and the app bootstrap are signed with RSA; clients verify them with `catalog.der`. Downloads are checked against SHA-256.

Known limits: prebuilt packages are imported from the Termux repository over HTTPS without checking its GPG signature, and source tarballs are not pinned by checksum. `pip` in the app also searches `pypi.flet.dev` for Android wheels.

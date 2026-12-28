# Site Third-Party Notices

[PACKAGES.md](PACKAGES.md) and [inventory.json](inventory.json) are a dated snapshot of the dependencies installed when these notices were collected. Observed versions describe those copies. They do not constrain dependency installation or require future installations to reproduce this graph.

The site installs its dependencies without a package lock. Run the tests after an update, then regenerate notices from the exact installed packages that will be distributed.

```sh
cd site
npm install --ignore-scripts --package-lock=false
npm test
cd ..
python3 third-party/site/regenerate.py
```

The standard-library generator walks installed packages, including nested and scoped dependencies, and copies their available LICENSE, NOTICE, COPYING, and COPYRIGHT files unchanged. It stages the complete snapshot before replacement, verifies that existing generated files still match their recorded hashes, and preserves unrelated or modified output by refusing to overwrite it. A failed replacement restores the previous snapshot. Use a fresh --output directory when maintaining custom notice files alongside generated material. Standard package names and versions produce readable directories, with safe suffixes for duplicate installations. Unusual metadata uses an opaque safe identifier. Missing notice files are recorded explicitly with the installed package's declared license. Consult upstream for missing attribution rather than inventing a copyright statement.

Include the regenerated notices with downstream distributions of the corresponding dependency code. The notice test validates snapshot file integrity without requiring particular package names, versions, a lockfile, node_modules, or network access. The snapshot should be refreshed whenever dependencies change.

The browser-facing installer JavaScript is first-party. The inventoried npm packages support Node server functions and release upload tooling. Transitive packages named cli-config or cli-exec are included when present in that installed graph. The separately invoked Vercel CLI is operator tooling installed through npx and carries its own dependency notices. Node, npm, Python, Xcode, Apple command-line tools, and Sparkle's signer are also operator prerequisites with their respective distributions.

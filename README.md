# Hockey Agent

Distribute registered-device iPhone and iPad builds and notarized Mac builds from a Vercel install page. Collect opted-in MetricKit diagnostics, keep reports and debug symbols private, and review crash frames by build.

**[Start with SETUP.md](SETUP.md).** Give that file to a coding agent in your app repository. It walks the agent and developer through Xcode discovery, signing, Vercel storage, crash collection, and the first verified release.

The kit supports native macOS and Mac Catalyst. Use an app-specific Vercel project and storage, and supply signing choices from your own Xcode setup. The Swift client can also be integrated independently of the packaging tools.

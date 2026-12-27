// Copy into a native macOS bundle target embedded by the Catalyst application.
import AppKit
import BetaMacInstall

@objc(InstallationHost)
@MainActor final class InstallationHost: NSObject {
    private let installation = MoveToApplications()
    @objc func checkInstallation(_ options: NSDictionary) {
        guard let gate = options["gate"] as? NSObject,
              let enabled = options["developerEnabled"] as? Bool,
              let prefixes = options["harnessPrefixes"] as? [String] else { return }
        let selector = NSSelectorFromString("applicationCanRelocate")
        let finishedSelector = NSSelectorFromString("applicationRelocationFinished")
        guard gate.responds(to: selector), gate.responds(to: finishedSelector) else { return }
        typealias Check = @convention(c) (AnyObject, Selector) -> Bool
        let function = unsafeBitCast(gate.method(for: selector), to: Check.self)
        typealias Finish = @convention(c) (AnyObject, Selector) -> Void
        let finished = unsafeBitCast(gate.method(for: finishedSelector), to: Finish.self)
        installation.checkOnce(developerEnabled: enabled, harnessPrefixes: prefixes,
            beginRelocation: { function(gate, selector) }, endRelocation: { finished(gate, finishedSelector) })
    }
}

#if targetEnvironment(macCatalyst)
import Foundation

/// Copy into the Catalyst app target. Keep the native host bundle name in the integration config.
@MainActor enum CatalystInstallationBridge {
    private static var checked = false
    private static var host: NSObject?
    private final class Gate: NSObject {
        let begin: () -> Bool
        let end: () -> Void
        init(begin: @escaping () -> Bool, end: @escaping () -> Void) { self.begin = begin; self.end = end }
        @objc func applicationCanRelocate() -> Bool { begin() }
        @objc func applicationRelocationFinished() { end() }
    }
    private static var gate: Gate?
    static func checkOnce(hostBundleName: String, developerEnabled: Bool,
                          harnessPrefixes: [String] = ["--uitesting", "--demo", "--test"],
                          beginRelocation: @escaping () -> Bool, endRelocation: @escaping () -> Void) {
        guard developerEnabled, !checked else { return }; checked = true
        DispatchQueue.main.async {
            guard let url = Bundle.main.builtInPlugInsURL?.appendingPathComponent(hostBundleName + ".bundle"),
                  let bundle = Bundle(url: url), bundle.load(),
                  let type = bundle.principalClass as? NSObject.Type else { return }
            let object = type.init()
            let selector = NSSelectorFromString("checkInstallation:")
            guard object.responds(to: selector) else { return }
            host = object
            let admission = Gate(begin: beginRelocation, end: endRelocation); gate = admission
            object.perform(selector, with: ["gate": admission, "developerEnabled": developerEnabled, "harnessPrefixes": harnessPrefixes] as NSDictionary)
        }
    }
}
#endif

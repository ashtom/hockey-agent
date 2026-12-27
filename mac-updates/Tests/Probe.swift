import Foundation

/// Run against the plug-in inside a built example .app. Starts no updater and opens no windows.
@main struct Probe {
    @MainActor static func main() async throws {
        let url = URL(fileURLWithPath: CommandLine.arguments[1])
        let bundle = try requireValue(Bundle(url: url))
        try bundle.loadAndReturnError()
        let type = try requireValue(bundle.principalClass as? NSObject.Type)
        let host = type.init()
        for name in ["setRestartCoordinator:", "startWithFeedURL:", "checkForUpdates"] {
            precondition(host.responds(to: NSSelectorFromString(name)))
        }
        let starting = host.perform(NSSelectorFromString("startWithFeedURL:"), with: URL(string: "https://invalid.example/appcast.xml")! as NSURL)
        precondition((starting?.takeUnretainedValue() as? NSNumber)?.boolValue == false)
        var savingError: String?
        var edit: String? = "A document is open"
        let bridge = HockeyMacUpdates(isBetaSession: { false }, prepare: { savingError ?? edit }, blocker: { edit })
        precondition(!bridge.start() && !bridge.checkForUpdates())
        func prepare() async -> String? {
            await withCheckedContinuation { result in
                bridge.prepareForUpdateRestart { result.resume(returning: $0 as String?) }
            }
        }
        let pendingEdit = await prepare()
        precondition(pendingEdit == edit)
        savingError = "Saving failed"
        let failedSave = await prepare()
        precondition(failedSave == savingError)
        savingError = nil
        edit = nil
        let saved = await prepare()
        precondition(saved == nil)
        edit = "Another window has work"
        precondition(bridge.updateRestartBlocker() == edit as NSString?)
        let safety = HockeyRestartProtection()
        let editor = HockeyRestartProtection.Editor()
        safety.register(editor)
        editor.unsaved = true
        precondition(safety.initialBlocker() != nil)
        let dirty = await safety.prepare { preconditionFailure("Dirty editor must prevent the save/relaunch path") }
        precondition(dirty == .unsaved)
        editor.unsaved = false
        let changedDuringSave = await safety.prepare { editor.busy = true; return true }
        precondition(changedDuringSave == .busy)
        editor.busy = false
        let newEditor = HockeyRestartProtection.Editor()
        let openedDuringSave = await safety.prepare { safety.register(newEditor); return true }
        precondition(openedDuringSave == .busy)
        var dismissed = false
        let sheet = UUID()
        safety.present(id: sheet) { dismissed = true }
        let ready = await safety.prepare { true }
        precondition(ready == .ready && dismissed && safety.finalBlocker(pendingWork: false) != nil)
        safety.dismissed(id: sheet)
        precondition(safety.finalBlocker(pendingWork: false) == nil)
        precondition(safety.finalBlocker(pendingWork: true) != nil)
        print("Loaded native updater, verified its selectors and exercised the restart callbacks.")
    }
    private enum Failure: Error { case missingBundleOrPrincipal }
    private static func requireValue<T>(_ value: T?) throws -> T {
        guard let value else { throw Failure.missingBundleOrPrincipal }
        return value
    }
}

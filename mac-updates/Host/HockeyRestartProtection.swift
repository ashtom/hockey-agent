#if os(macOS) || targetEnvironment(macCatalyst)
import SwiftUI


/// The updater belongs to the process. Finish checking *every* window before dismissing
/// anything, including a clean sheet covering an editor in another window.
@MainActor final class HockeyRestartProtection: NSObject {
    static let shared = HockeyRestartProtection()
    enum Decision: Equatable {
        case ready, unsaved, busy

        var message: String? {
            switch self {
            case .ready: nil
            case .unsaved: "Save your changes before restarting the app. Then choose Check for Updates… again."
            case .busy: "Wait for the current operation to finish, then choose Check for Updates… again."
            }
        }
    }

    /// Keep a covered editor registered for the lifetime of its SwiftUI state, even
    /// when a nested presentation takes it off screen. Never retain a closed draft.
    @MainActor final class Editor {
        var unsaved = false
        var busy = false
        var barrier: (@MainActor () async -> Bool)?
    }

    private let editors = NSHashTable<Editor>.weakObjects()
    private var sheets: [(id: UUID, dismiss: @MainActor () -> Void)] = []
    private var preparing = false

    func register(_ editor: Editor) { editors.add(editor) }

    func present(id: UUID, dismiss: @escaping @MainActor () -> Void) {
        dismissed(id: id)
        sheets.append((id, dismiss))
    }

    func dismissed(id: UUID) { sheets.removeAll { $0.id == id } }

    private var state: Decision {
        let active = editors.allObjects
        if active.contains(where: \.unsaved) { return .unsaved }
        if active.contains(where: \.busy) { return .busy }
        return .ready
    }

    func prepare(flush: @MainActor () async -> Bool) async -> Decision {
        guard !preparing else { return .busy }
        preparing = true
        defer { preparing = false }
        guard state == .ready else { return state }
        let visible = sheets.map(\.id)
        let active = editors.allObjects
        for editor in active {
            if let barrier = editor.barrier, !(await barrier()) { return .unsaved }
        }
        guard await flush() else { return .unsaved }
        // A new presentation or input can arrive while a local save is running.
        guard state == .ready else { return state }
        guard visible == sheets.map(\.id),
              editors.allObjects.allSatisfy({ current in active.contains { $0 === current } }) else { return .busy }
        for sheet in sheets.reversed() { sheet.dismiss() }
        return .ready
    }


    /// A clean dismissible sheet is handled by prepare; dirty or active work blocks entry.
    func initialBlocker() -> String? { preparing ? Decision.busy.message : state.message }

    func finalBlocker(pendingWork: Bool) -> String? {
        state.message ?? ((preparing || pendingWork || !sheets.isEmpty) ? Decision.busy.message : nil)
    }
}
extension View {
    /// Only the editor knows what constitutes an edit. Search terms, focus, and
    /// a non-dismissible sheet are not evidence of unsaved changes.
    @ViewBuilder func hockeyUpdateRestartProtection(unsaved: Bool = false, busy: Bool = false) -> some View {
        #if os(macOS) || targetEnvironment(macCatalyst)
        modifier(UpdateEditorProtection(unsaved: unsaved, busy: busy))
        #else
        self
        #endif
    }

    @ViewBuilder func hockeyUpdateRestartBarrier(_ barrier: @escaping @MainActor () async -> Bool) -> some View {
        #if os(macOS) || targetEnvironment(macCatalyst)
        modifier(UpdateEditorProtection(barrier: barrier))
        #else
        self
        #endif
    }

    @ViewBuilder func hockeyUpdateRestartSheet() -> some View {
        #if os(macOS) || targetEnvironment(macCatalyst)
        modifier(UpdateSheetRegistration())
        #else
        self
        #endif
    }
}

#if os(macOS) || targetEnvironment(macCatalyst)
private struct UpdateEditorProtection: ViewModifier {
    var unsaved = false
    var busy = false
    var barrier: (@MainActor () async -> Bool)?
    @State private var editor = HockeyRestartProtection.Editor()

    func body(content: Content) -> some View {
        content.onAppear { update() }.onChange(of: [unsaved, busy]) { _ in update() }
    }

    private func update() {
        editor.unsaved = unsaved
        editor.busy = busy
        editor.barrier = barrier
        HockeyRestartProtection.shared.register(editor)
    }
}

private struct UpdateSheetRegistration: ViewModifier {
    @Environment(\.dismiss) private var dismiss
    @State private var id = UUID()

    func body(content: Content) -> some View {
        content.onAppear {
            HockeyRestartProtection.shared.present(id: id) { dismiss() }
        }.onDisappear { HockeyRestartProtection.shared.dismissed(id: id) }
    }
}
#endif

#endif

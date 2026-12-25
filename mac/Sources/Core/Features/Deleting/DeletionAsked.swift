// The question a window asks before something is deleted. One stands at a
// time, over the whole window, whichever row or page the owner asked from.
// Each window has its own, found by the window's navigation, and a picture
// starts it from its fixture's `local`.

import LinkRecords
import Observation

/// What one window asks about deleting.
@MainActor @Observable public final class DeletionAsked {
    private var asked: Asked?
    /// What a picture asks about from the start, until it can be drawn.
    @ObservationIgnored private var seeded: Seeded?

    init() {}

    /// Asks whether to delete this. Its acts go through `acts`.
    public func ask(_ deletion: any Deletion, acts: ActRunner) {
        end()
        asked = Asked(deletion: deletion, acts: acts)
    }

    /// The deletion to ask about now. None while the window shows another
    /// source, such as the trial copy, or once the chat was deleted elsewhere.
    public func shown(acts: ActRunner?, in store: Store) -> (any Deletion)? {
        guard let asked, asked.acts === acts else { return nil }
        if case .chat(let chat) = asked.deletion.thing, store.sessions[chat] == nil {
            return nil
        }
        return asked.deletion
    }

    /// The owner took the question back, or the service deleted it.
    public func end() {
        if let asked { leave(asked.deletion) }
        asked = nil
    }

    /// Asks what a picture's fixture starts with, once it is there to be
    /// drawn.
    public func askSeeded(home: String?, acts: ActRunner, in store: Store) {
        switch seeded {
        case nil: return
        case .chat(let chat):
            guard let shown = store.sessions[chat] else { return }
            ask(ChatDelete(of: shown, in: store, home: home, acts: acts), acts: acts)
        case .job(let job):
            ask(deletion(ofJob: job, acts: acts), acts: acts)
        case .skill(let skill):
            ask(deletion(ofSkill: skill, acts: acts), acts: acts)
        }
        seeded = nil
    }

    /// The window's own, made the first time the window asks.
    public static func of(_ navigation: Navigation, local: [String: Json]) -> DeletionAsked {
        windows.of(navigation) {
            let window = DeletionAsked()
            if case .string(let chat) = local["deleting.chat"] {
                window.seeded = .chat(SessionId(rawValue: chat))
            } else if case .string(let job) = local["deleting.job"] {
                window.seeded = .job(JobId(rawValue: job))
            } else if case .string(let skill) = local["deleting.skill"] {
                window.seeded = .skill(SkillName(rawValue: skill))
            }
            return window
        }
    }

    private struct Asked {
        let deletion: any Deletion
        let acts: ActRunner
    }

    private enum Seeded {
        case chat(SessionId)
        case job(JobId)
        case skill(SkillName)
    }
}

/// Lets go of the act of a question that closed, so nothing more of it is
/// drawn or sent.
@MainActor private func leave(_ deletion: some Deletion) {
    deletion.control.leave()
}

@MainActor private let windows = KeptPerWindow<DeletionAsked>()

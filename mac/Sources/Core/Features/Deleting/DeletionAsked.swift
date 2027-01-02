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
    /// source, such as the trial copy, or once what it is about was deleted elsewhere,
    /// and then never again: brought back, it is not what the owner asked about.
    public func shown(acts: ActRunner?) -> (any Deletion)? {
        guard let asked else { return nil }
        // Also while another source is shown, as the chat may be back before this one is.
        if asked.deletion.isPointless { asked.isOver = true }
        return asked.isOver || asked.acts !== acts ? nil : asked.deletion
    }

    /// The owner took the question back. Once the yes is on its way that is
    /// too late, so the question stays until it can say how that went.
    public func cancel() {
        guard let asked, asked.deletion.state != .sending else { return }
        end()
    }

    /// The act of the deletion asked about came to this state. The question
    /// closes once it is deleted, and once the owner would rather see what
    /// was saved: the stream keeps the page behind it true, and after a
    /// dropped connection every page is read again.
    public func came(to state: ActState, navigation: Navigation) {
        guard let deletion = asked?.deletion else { return }
        switch state {
        case .done:
            // What was to go too and stayed is said first, until the owner closes it.
            if deletion.leftBehind == nil { end() }
            navigation.deleted(deletion.thing)
        case .ended(.forgotten):
            end()
        default: break
        }
    }

    private func end() {
        if let asked { leave(asked.deletion) }
        asked = nil
    }

    /// Asks what a picture's fixture starts with, once it is there to be
    /// drawn.
    public func askSeeded(acts: ActRunner, in store: Store) {
        switch seeded {
        case nil: return
        case .chat(let chat):
            guard let shown = store.sessions[chat] else { return }
            ask(ChatDelete(of: shown, in: store, acts: acts), acts: acts)
        case .chats(let chats, let group):
            let shown = chats.compactMap { store.sessions[$0] }
            // A window just opened holds the chat it shows before the others.
            guard shown.count == chats.count,
                let picked = PickedDelete(of: shown, group, in: store, acts: acts)
            else { return }
            ask(picked, acts: acts)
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
            } else if let chats = seededSessions(local["deleting.chats"]) {
                window.seeded = .chats(chats, .picked)
            } else if let chats = seededSessions(local["deleting.every_chat"]) {
                window.seeded = .chats(chats, .all)
            } else if case .string(let job) = local["deleting.job"] {
                window.seeded = .job(JobId(rawValue: job))
            } else if case .string(let skill) = local["deleting.skill"] {
                window.seeded = .skill(SkillName(rawValue: skill))
            }
            return window
        }
    }

    // A class, so the view that learns in its body that the question is over can note
    // it there. Noting it changes nothing that the view draws.
    private final class Asked {
        let deletion: any Deletion
        let acts: ActRunner
        var isOver = false

        init(deletion: any Deletion, acts: ActRunner) {
            self.deletion = deletion
            self.acts = acts
        }
    }

    private enum Seeded {
        case chat(SessionId)
        case chats([SessionId], ChatGroup)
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

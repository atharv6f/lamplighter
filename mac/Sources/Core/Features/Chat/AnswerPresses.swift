// What the owner presses in the menu beside the send button. How much the
// model thinks and how long it answers may be changed at any time, and pressed
// faster than the service answers.

import LinkRecords
import Observation

/// What the owner picked of how a chat is answered. Nil for what they left.
public struct HowPicked: Sendable, Equatable {
    /// How much the model thinks.
    public var thinking: Thinking?
    /// How long its answers are.
    public var answers: AnswerStyle?

    /// Nothing picked, or these.
    public init(thinking: Thinking? = nil, answers: AnswerStyle? = nil) {
        self.thinking = thinking
        self.answers = answers
    }

    /// What was picked, in place of what was set.
    func over(_ set: HowAnswered) -> HowAnswered {
        HowAnswered(thinking: thinking ?? set.thinking, answers: answers ?? set.answers)
    }
}

/// Setting how the messages of one chat are answered. A press shows at once.
/// One made while another is on its way goes after it, and only the newest of
/// those does.
@MainActor @Observable public final class ChatAnswering {
    /// The act. None on a source that takes no act.
    public let set: ActControl<SessionSetAnsweringParams, SessionSetAnsweringReturns>?
    /// What was pressed and is not in the chat's record yet.
    public private(set) var picked = HowPicked()
    @ObservationIgnored private let session: SessionId

    /// The presses of a chat drawn from a source with this act runner.
    init(session: SessionId, acts: ActRunner?) {
        self.session = session
        set = acts?.control(for: Calls.sessionSetAnswering)
    }

    /// The owner picked how much the model thinks.
    public func think(_ thinking: Thinking) async {
        picked.thinking = thinking
        await send()
    }

    /// The owner picked how long the answers are.
    public func answer(_ answers: AnswerStyle) async {
        picked.answers = answers
        await send()
    }

    private func send() async {
        // The press that is on its way sends this one after it.
        guard let set, set.state.isAtAnEnd else { return }
        var sent: HowPicked?
        // The chat's record may have let the press go before its answer came.
        while sent != picked, picked != HowPicked() {
            let next = picked
            sent = next
            await set.press(
                SessionSetAnsweringParams(
                    session: session, thinking: next.thinking, answers: next.answers))
            // The menu goes back to what the chat is set to.
            guard set.state == .done else {
                picked = HowPicked()
                return
            }
        }
    }

    /// The chat's record changed. What was pressed is let go once it says so.
    public func recorded(_ how: HowAnswered) {
        if picked.over(how) == how { picked = HowPicked() }
    }

    /// The owner left the chat.
    func leave() {
        set?.leave()
    }
}

/// "Use for new chats": the main model, and how new chats are answered.
@MainActor @Observable public final class NewChatsPresses {
    /// Gives the settings the main model.
    public let main: SetModelsPresses
    /// Saves how new chats are answered. None on a source that takes no act.
    public let how: ActControl<SettingsSetParams, SettingsSetReturns>?
    @ObservationIgnored private let loader: ReadLoader

    /// The presses of a page drawn from a source with this loader and this act
    /// runner.
    public init(acts: ActRunner?, loader: ReadLoader) {
        self.loader = loader
        main = SetModelsPresses(acts: acts, steps: nil, source: .main)
        how = acts?.control(for: Calls.settingsSet)
    }

    /// The owner pressed it. Only what is not so already is saved.
    public func use(_ new: ForNewChats) async {
        if let model = new.model, let mark = ModelsMark(loader) {
            await main.give(.main, .named(model), mark.rev, mark.stillAsShown)
        }
        await save(thinking: new.thinking, answers: new.answers)
    }

    /// The owner picked how much the models of new chats think, or how long
    /// they answer.
    public func save(thinking: Thinking? = nil, answers: AnswerStyle? = nil) async {
        guard thinking != nil || answers != nil,
            let rev = loader.state(Calls.settingsGet, SettingsGetParams()).answer?.rev
        else { return }
        await how?.press(
            SettingsSetParams(defaultThinking: thinking, defaultAnswers: answers, rev: rev)
        ) { [loader] in
            loader.state(Calls.settingsGet, SettingsGetParams()).answer?.rev == rev
        }
    }

    /// The owner left the page.
    public func leave() {
        main.leave()
        how?.leave()
    }
}

/// The presses of the menu for a chat not yet started. What is picked waits
/// with the first message.
@MainActor @Observable public final class NewChatAnswering {
    /// Gives the chat its model.
    public let own: OwnModelPick
    /// "Use for new chats".
    public let forNewChats: NewChatsPresses
    /// Whether the menu is open.
    public var isMenuOpen = false {
        didSet { if !isMenuOpen { typed = "" } }
    }
    /// What is typed in its search box.
    public var typed = ""
    @ObservationIgnored private let start: HomeStart

    /// The presses for this start, drawn from a source with this loader and
    /// this act runner.
    public init(start: HomeStart, acts: ActRunner?, loader: ReadLoader) {
        self.start = start
        own = OwnModelPick(acts: acts, loader: loader) { start.model = $0 }
        forNewChats = NewChatsPresses(acts: acts, loader: loader)
    }

    /// The owner picked a model. The menu stays open, unless it can't be used.
    public func pick(_ pick: ModelPick, standard: String?) async {
        typed = ""
        await own.pick(pick, standard: standard)
        if own.isTurnedDown { isMenuOpen = false }
    }

    /// The owner picked how much it thinks.
    public func think(_ thinking: Thinking) {
        start.how.thinking = thinking
    }

    /// The owner picked how long it answers.
    public func answer(_ answers: AnswerStyle) {
        start.how.answers = answers
    }

    /// The owner left the page.
    public func leave() {
        own.adding.leave()
        forNewChats.leave()
    }
}

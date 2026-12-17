// The box on a skill's page: what the owner sends starts a chat with this
// skill named, so the skill is loaded for that first message. The chat opens
// once the service saved it; a draft that did not go stays in the box.

import LinkRecords
import Observation

/// The box on a skill's page, and the act that starts its chat.
@MainActor @Observable public final class SkillChatStart {
    /// What the owner typed.
    public var draft = ""
    /// The skill the chat names.
    public let skill: SkillName
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    @ObservationIgnored private let navigation: Navigation

    /// The box of the skill's page, on the source whose runner this is.
    public init(skill: SkillName, acts: ActRunner?, navigation: Navigation) {
        self.skill = skill
        control = acts?.control(for: Calls.sessionStart)
        self.navigation = navigation
    }

    /// Whether there is a message to send: a draft with more than spaces.
    public var hasMessage: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// Sends the draft as a new chat's first message with the skill named,
    /// and opens the chat once the service saved it.
    public func send() async {
        guard let control, hasMessage else { return }
        await control.press(SessionStartParams(text: draft, private: false, skill: skill))
        openIfStarted()
    }

    /// The owner pressed the confirming control of the challenge's card.
    public func confirm() async {
        await control?.pressConfirming()
        openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        await control?.tryAgain()
        openIfStarted()
    }

    private func openIfStarted() {
        guard let started = control?.result else { return }
        draft = ""
        navigation.open(.chat(started.session.id))
    }
}

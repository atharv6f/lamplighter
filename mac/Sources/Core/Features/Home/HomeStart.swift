// Starting a chat from the home page: the owner's first message, private or
// not, goes as `session.start`, and the new chat opens once it is saved,
// also when the service asked for a confirmation first or no answer came at
// once. A start of another kind may first do its own work with the new chat,
// such as moving it into a folder. A draft that did not go stays in the box.

import LinkRecords
import Observation
import Words

/// The home page's composer: its draft, its private switch, and the act that
/// starts the chat.
@MainActor @Observable public final class HomeStart {
    /// What the owner typed.
    public var draft = ""
    /// Whether the chat starts private.
    public var isPrivate = false
    /// The model the chat starts on, by its name in the settings, as the
    /// line under the composer set it. Nil: the main model.
    public var model: String?
    /// Whether a picked model is not in the settings yet. A chat started now
    /// would go to the main model.
    public var waitsForModel = false
    /// The permission mode the chat starts in, as the mode control in the
    /// composer set it. Nil: the owner's default, which the service picks.
    public var mode: PermissionMode?
    /// A skill the owner picked from the list a "/" opens, which goes with
    /// the first message. Nil: Lamplighter picks one by itself when a task
    /// fits.
    public var pickedSkill: SkillName?
    /// The images the owner added to the first message. None on the reader.
    public let images: AddedImages?
    /// The start of another kind that a part of another area chose, by the
    /// name that area gives it, such as a chat on a repository. While one is
    /// chosen, the home page draws that area's parts in place of its own
    /// centre, and the area's own act starts the chat. Nil: a plain chat.
    public private(set) var chosen: String?
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    @ObservationIgnored private let navigation: Navigation
    /// What an area does with the new chat once the service saved it,
    /// before the chat opens. Done once.
    @ObservationIgnored private var afterStart: (@MainActor (SessionId) async -> Void)?

    /// The composer of the source whose act runner this is, with the words
    /// and the start of another kind the home page was opened with.
    public init(acts: ActRunner?, navigation: Navigation) {
        control = acts?.control(for: Calls.sessionStart)
        images = acts?.addedImages()
        self.navigation = navigation
        chosen = navigation.takeHomeStart()
        draft = navigation.takeHomeDraft()
    }

    /// Whether there is a message to send: a draft with more than spaces, or
    /// an image. An image or a model still on its way, or an image that did not
    /// come through, holds it.
    public var hasMessage: Bool {
        let added = images?.images ?? []
        return images?.allReady != false && !waitsForModel
            && (!added.isEmpty || draft.contains { !$0.isWhitespace })
    }

    /// Chooses a start of another kind by its name, or nil to go back to a
    /// plain chat. `whenStarted` is what the start's area does with the new
    /// chat once the service saved it and before it opens, such as moving it
    /// into a folder; going back to a plain chat drops it.
    public func choose(
        _ start: String?, whenStarted: (@MainActor (SessionId) async -> Void)? = nil
    ) {
        chosen = start
        afterStart = start == nil ? nil : whenStarted
        if start == nil { navigation.startedPlain() }
    }

    /// Gives a plain chat work to do once the service saved it and before it
    /// opens, such as moving it into a folder; nil drops it. Unlike a start
    /// of another kind, the page keeps its own centre and composer.
    public func doOnceStarted(_ work: (@MainActor (SessionId) async -> Void)?) {
        afterStart = work
    }

    /// Sends the draft as the chat's first message, and opens the chat once
    /// the service saved it. Returns once the act has its answer, or none.
    public func send() async {
        guard let control, hasMessage else { return }
        await control.press(
            SessionStartParams(
                text: draft, private: isPrivate, mode: mode, skill: pickedSkill,
                images: imageIds(of: images?.images ?? []), model: model))
        await openIfStarted()
    }

    /// The owner picked a skill from the list over the composer. The "/" and
    /// what was typed after it leave the draft. Nothing is sent.
    public func pick(_ skill: SkillName) {
        pickedSkill = skill
        draft = ""
    }

    /// The owner pressed the confirming control of the challenge's card.
    public func confirm() async {
        await control?.pressConfirming()
        await openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        await control?.tryAgain()
        await openIfStarted()
    }

    /// Once the service saved the new chat: empties the box, lets an area do
    /// its work with the chat, then opens it. A refusal that says it saved
    /// the chat anyway, at the day's cap or with the model on this Mac down,
    /// names no chat to open, so it only empties the box: a second press
    /// would start a second chat.
    private func openIfStarted() async {
        if case .refused(let refused) = control?.state, refused.refusal?.effect == .done {
            emptyTheBox()
            return
        }
        guard let started = control?.result else { return }
        emptyTheBox()
        let session = started.session.id
        let work = afterStart
        afterStart = nil
        await work?(session)
        navigation.open(.chat(session))
    }

    private func emptyTheBox() {
        draft = ""
        _ = images?.take()
        isPrivate = false
        model = nil
        mode = nil
        pickedSkill = nil
    }
}

/// The words under a composer that starts a chat, while its first message
/// is on its way and when no answer came.
public enum StartWords {
    /// At once after the press, so the owner sees the message is going.
    public static let sending: AppWords = "Sending your message…"
    /// No answer came, after the one repeat. It may still have been saved,
    /// so the words say so, and "See what was saved" finds out.
    public static let notConfirmed: AppWords =
        "Lamplighter did not answer, so your message may not have been sent."
}

/// What a composer that starts a chat shows under itself for its act's
/// state: words while the message is on its way, and words that name the
/// message when no answer came. Every other state is as any act shows it.
public func startAfter(_ state: ActState, canTryAgain: Bool, proofNotPossible: Bool) -> ActAfter? {
    switch state {
    case .sending:
        return ActAfter(lead: StartWords.sending)
    case .notConfirmed:
        return ActAfter(
            lead: StartWords.notConfirmed,
            offers: canTryAgain ? [.tryAgain, .seeWhatWasSaved] : [.seeWhatWasSaved])
    default:
        return actAfter(state, canTryAgain: canTryAgain, proofNotPossible: proofNotPossible)
    }
}

extension HomeStart: SkillPicking {}

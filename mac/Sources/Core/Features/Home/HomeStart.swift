// Starting a chat from the home page: the owner's first message goes as `session.start`, or as `code.start` with the repositories the
// owner picked, and the new chat opens once it is saved, also when the
// service asked for a confirmation first or no answer came at once. A start
// of another kind may first do its own work with the new chat, such as
// moving it into a folder. A draft that did not go stays in the box.

import LinkRecords
import Observation
import Words

/// The home page's composer: its draft, and the act that starts the chat.
@MainActor @Observable public final class HomeStart {
    /// What the owner typed.
    public var draft: String {
        get { unsent.text }
        set { unsent.text = newValue }
    }
    /// The model the chat starts on, by its name in the settings, as the
    /// menu beside the send button set it. Nil: the main model.
    public var model: String? {
        get { unsent.model }
        set { unsent.model = newValue }
    }
    /// How much its model thinks and how long it answers, as the same menu set
    /// them. What the owner left is their default, which the service picks.
    public var how: HowPicked {
        get { unsent.how }
        set { unsent.how = newValue }
    }
    /// Whether a picked model is not in the settings yet. A chat started now
    /// would go to the main model.
    public var waitsForModel = false
    /// The permission mode the chat starts in, as the mode control in the
    /// composer set it. Nil: the owner's default, which the service picks.
    public var mode: PermissionMode? {
        get { unsent.mode }
        set { unsent.mode = newValue }
    }
    /// A skill the owner picked from the list a "/" opens, which goes with
    /// the first message. Nil: Lamplighter picks one by itself when a task
    /// fits.
    public var pickedSkill: SkillName? {
        get { unsent.skill }
        set { unsent.skill = newValue }
    }
    /// The images and files the owner added to the first message. None on the reader.
    public var attachments: Attachments? { unsent.attachments }
    /// The chats, jobs and saved facts linked in the first message.
    public var links: DraftLinks { unsent.links }
    /// A chat not yet started is no chat of the list.
    public var linksInto: SessionId? { nil }
    /// The repositories the chat works in, by their names on GitHub, in the
    /// order they were picked. With none it is a chat like any other.
    public var repos: [String] { unsent.repos }
    /// The start of another kind that a part of another area chose, by the
    /// name that area gives it, such as a review of a pull request. While one is
    /// chosen, the home page draws that area's parts in place of its own
    /// centre, and the area's own act starts the chat. Nil: a plain chat.
    public private(set) var chosen: String?
    /// Whether the page's own composer starts the chat: a plain one, and one
    /// that sets up a job, which differs only in what the page asks.
    public var startsHere: Bool { chosen == nil || setsUpAJob }
    /// Whether the chat is to set up a job.
    public var setsUpAJob: Bool { chosen == JobsRoutes.setUpStart }
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    /// The act of a chat in the repositories picked. None on the reader.
    public let codeControl: ActControl<CodeStartParams, CodeStartReturns>?
    /// Whether the last press started a chat in repositories, so the page
    /// says what came of that act and not of the other one.
    public private(set) var pressedForCode = false
    private var unsent: NewChatDraft
    /// The words the home page was opened with, such as an example.
    @ObservationIgnored private let given: String
    /// Where the message goes when the owner leaves, if they made the given
    /// words into one of their own.
    @ObservationIgnored private let kept: NewChatDraft?
    @ObservationIgnored private let navigation: Navigation
    @ObservationIgnored private let acts: ActRunner?
    /// What an area does with the new chat once the service saved it,
    /// before the chat opens. Done once.
    @ObservationIgnored private var afterStart: (@MainActor (SessionId) async -> Void)?

    /// The composer of the source whose act runner this is, with the words
    /// and the start of another kind the home page was opened with. Without
    /// words, a chat that starts here goes on with `unsent`, what the owner had
    /// written: a job half described is there again when they come back.
    public init(acts: ActRunner?, navigation: Navigation, unsent: NewChatDraft? = nil) {
        control = acts?.control(for: Calls.sessionStart)
        codeControl = acts?.control(for: Calls.codeStart)
        self.navigation = navigation
        self.acts = acts
        let start = navigation.takeHomeStart()
        let words = navigation.takeHomeDraft()
        chosen = start
        given = words
        kept = start == nil && !words.isEmpty ? unsent : nil
        let linked = navigation.takeHomeLink()
        if let unsent, words.isEmpty, start == nil || start == JobsRoutes.setUpStart {
            self.unsent = unsent
            if start != nil { unsent.repos = [] }
        } else {
            self.unsent = NewChatDraft(attachments: acts?.attachments())
            self.unsent.text = words
        }
        if let linked { links.add(linked) }
    }

    /// Whether there is a message to send: a draft with more than spaces, an
    /// image, a file or a link. A file or a model still on its way, or a file that did
    /// not come through, holds it.
    public var hasMessage: Bool {
        attachments?.allReady != false && !waitsForModel && unsent.isWritten && !unsent.isGoing
    }

    /// Whether the first message is on its way.
    public var isSending: Bool {
        control?.state == .sending || codeControl?.state == .sending
    }

    /// Picks a repository, or lets it go again. One more than a chat can
    /// work in is not picked.
    public func pickOrLetGo(repo: String) {
        if repos.contains(repo) {
            unsent.repos.removeAll { $0 == repo }
        } else if repos.count < mostRepos {
            unsent.repos.append(repo)
        }
    }

    /// Lets go of what is no longer among the repositories GitHub lists, so
    /// a chat never starts in one the page does not show.
    public func keepOnly(listed: [String]) {
        unsent.repos.removeAll { !listed.contains($0) }
    }

    /// Chooses a start of another kind by its name, or nil to go back to a
    /// plain chat. `whenStarted` is what the start's area does with the new
    /// chat once the service saved it and before it opens, such as moving it
    /// into a folder; going back to a plain chat drops it.
    public func choose(
        _ start: String?, whenStarted: (@MainActor (SessionId) async -> Void)? = nil
    ) {
        chosen = start
        if start != nil { unsent.repos = [] }
        afterStart = start == nil ? nil : whenStarted
    }

    /// Sends the draft as the chat's first message, and opens the chat once
    /// the service saved it. `sendOut` says that the page told the owner which
    /// linked things go to a paid model, and `lettingOut` names the picked skill
    /// when it was one of them. Returns once the act has its answer, or none.
    public func send(sendOut: Bool, lettingOut: SkillName? = nil) async {
        guard hasMessage, !isSending else { return }
        pressedForCode = !repos.isEmpty
        let added = attachments?.all ?? []
        let images = imageIds(of: added), files = fileIds(of: added)
        let linked = linkIds(of: links.all)
        unsent.isGoing = true
        await acts?.letOut(lettingOut)
        if pressedForCode {
            await codeControl?.press(
                CodeStartParams(
                    repos: repos, text: draft, mode: mode, skill: pickedSkill,
                    images: images, files: files, links: linked, model: model,
                    thinking: how.thinking, answers: how.answers,
                    sendOut: sendOut ? true : nil))
        } else {
            await control?.press(
                SessionStartParams(
                    text: draft, mode: mode, skill: pickedSkill, images: images,
                    files: files, links: linked, model: model, thinking: how.thinking,
                    answers: how.answers, sendOut: sendOut ? true : nil))
        }
        unsent.isGoing = false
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
        if pressedForCode {
            await codeControl?.pressConfirming()
        } else {
            await control?.pressConfirming()
        }
        await openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        if pressedForCode {
            await codeControl?.tryAgain()
        } else {
            await control?.tryAgain()
        }
        await openIfStarted()
    }

    /// Holds an example the owner made into a message of their own, as one
    /// they wrote from the start. Only one is held, so a message that waits
    /// already stays and this one goes.
    private func holdChangedWords() {
        guard let kept, !kept.isWritten, !unsent.isGoing,
            draft != given || attachments?.all.isEmpty == false || !links.all.isEmpty
        else { return }
        kept.take(from: unsent)
        unsent = kept
    }

    /// The owner left the page: nothing is confirmed, or sent again, on it.
    /// What they chose for a chat they wrote nothing for goes.
    public func leave() {
        holdChangedWords()
        if !unsent.isWritten { unsent.empty() }
        control?.leave()
        codeControl?.leave()
    }

    /// Once the service saved the new chat: empties the box, lets an area do
    /// its work with the chat, then opens it. A refusal that says it saved
    /// the chat anyway, at the day's cap or with the model on this Mac down,
    /// names no chat to open, so it only empties the box: a second press
    /// would start a second chat.
    private func openIfStarted() async {
        let state = pressedForCode ? codeControl?.state : control?.state
        if case .refused(let refused) = state, refused.refusal?.effect == .done {
            unsent.empty()
            return
        }
        let started = pressedForCode ? codeControl?.result?.session : control?.result?.session
        guard let session = started?.id else { return }
        unsent.empty()
        let work = afterStart
        afterStart = nil
        await work?(session)
        navigation.open(.chat(session))
    }
}

/// How many repositories one chat can work in. The service refuses more.
public let mostRepos = 10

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

extension HomeStart: SkillPicking, LinkPicking {}

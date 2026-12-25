// One chat as its page holds it while it is open: the reads of its
// timeline, the owner's sends on their way, its replies' formatted forms,
// the draft in the composer, the act that stops its run, and the endings the
// owner chose to leave as they are. The page is made from these and the
// store each time it draws.

import LinkRecords
import Observation

/// An open chat.
@MainActor @Observable public final class OpenChat {
    /// The chat.
    public let session: SessionId
    /// The reads of its timeline.
    public let timeline: ChatTimeline
    /// The owner's sends. Nil on a source that takes no act, such as the
    /// reader of a stopped service.
    public let sends: ChatSends?
    /// The act of the composer's stop. Nil where no act can go.
    public let stop: ActControl<SessionStopParams, SessionStopReturns>?
    /// The act of "Carry on with the model on this Mac" at the day's cap.
    /// Nil where no act can go.
    public let carryOnHere: ActControl<RunAgainParams, RunAgainReturns>?
    /// The Private switch, and what follows a run that got no answer.
    public let privacy: ChatPrivacy
    /// The model of this chat, when the owner sets one for it.
    public let model: ChatModel
    /// The formatted form of each reply drawn.
    public let replyForms = ReplyForms()
    /// What the owner typed and has not sent. It is still there when they
    /// come back from another page.
    public var draft: String {
        get { unsent.text }
        set { unsent.text = newValue }
    }
    /// A skill the owner picked from the list over the composer, which goes
    /// with the next message. Nil: Lamplighter picks one by itself when a
    /// task fits.
    public var pickedSkill: SkillName? {
        get { unsent.skill }
        set { unsent.skill = newValue }
    }
    /// The images the owner added and has not sent. Nil where no act can go.
    public var images: AddedImages? { unsent.images }
    /// How many times the owner asked for the list of modes from the chat's
    /// own rows. The mode's control opens its list at each.
    public private(set) var modeAsks = 0
    /// The runs whose ending the owner left as it is, with "Leave it".
    public private(set) var leftAlone: Set<RunId> = []

    private let unsent: ChatDraft
    @ObservationIgnored private let source: Source

    /// Opens the chat on a source, with what the owner had typed in it. A
    /// chat not opened before starts with `typed`.
    public init(session: SessionId, source: Source, acts: ActRunner?, typed: String = "") {
        self.session = session
        self.source = source
        let timeline = ChatTimeline(session: session, loader: source.loader)
        self.timeline = timeline
        sends = acts.map { acts in
            ChatSends(session: session, acts: acts, store: source.store) {
                await timeline.readAgain()
            }
        }
        stop = acts?.control(for: Calls.sessionStop)
        carryOnHere = acts?.control(for: Calls.runAgain)
        privacy = ChatPrivacy(session: session, acts: acts, loader: source.loader) {
            source.privateOffer(of: session)
        }
        model = ChatModel(session: session, acts: acts, loader: source.loader)
        unsent = acts?.draft(of: session, typed: typed) ?? ChatDraft(text: typed, images: nil)
    }

    /// The page, from the store and the reads.
    public var page: ChatPage {
        chatPage(
            ChatInputs(
                session: session,
                sessionRead: source.loader.state(
                    Calls.sessionGet, SessionGetParams(session: session)),
                timelineRead: timeline.newest, sends: sends?.rows ?? [], leftAlone: leftAlone,
                waitsForModel: source.modelWait(of: session) != nil),
            store: source.store)
    }

    /// The page as the stretch read around one item, as a search hit opens
    /// it. The screen holds that read.
    public func stretch(around item: ItemId) -> ChatPage {
        chatStretchPage(
            ChatInputs(
                session: session,
                sessionRead: source.loader.state(
                    Calls.sessionGet, SessionGetParams(session: session)),
                timelineRead: timeline.newest, sends: [], leftAlone: leftAlone,
                waitsForModel: source.modelWait(of: session) != nil),
            around: item,
            read: source.loader.state(
                Calls.sessionTimeline, SessionTimelineParams(session: session, around: item)),
            store: source.store)
    }

    /// Whether the draft holds anything to send: words, or an image.
    public var hasDraft: Bool {
        hasWords || images?.images.isEmpty == false
    }

    /// Whether the draft can go now. An image still on its way, or one that
    /// did not come through, holds it.
    public var canSend: Bool {
        hasDraft && images?.allReady != false
    }

    private var hasWords: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// The owner pressed Return, or the round button: the draft goes, and
    /// the composer empties at once. A text that saved nothing comes back
    /// into an empty composer.
    public func send() async {
        guard let sends, canSend else { return }
        let text = draft
        let skill = pickedSkill
        let added = images?.take() ?? []
        draft = ""
        pickedSkill = nil
        await sends.send(text, skill: skill, images: added)
        takeBack()
    }

    /// The owner picked a skill from the list over the composer. The "/" and
    /// what was typed after it leave the draft, and the skill waits for the
    /// next message. Nothing is sent.
    public func pick(_ skill: SkillName) {
        pickedSkill = skill
        draft = ""
    }

    /// The owner pressed "Continue" under a stopped run: the control's own
    /// words go as the owner's message.
    public func carryOn() async {
        await sends?.send(ChatWords.carryOnMessage.text)
        takeBack()
    }

    /// The owner pressed "Change" beside the line that says the mode blocked
    /// a change.
    public func askForModes() {
        modeAsks += 1
    }

    /// The owner pressed "Leave it" under a run that ended. Nothing is sent:
    /// the controls go away.
    public func leave(_ run: RunId) {
        leftAlone.insert(run)
    }

    /// The owner pressed "Carry on with the model on this Mac" under a run
    /// stopped at the day's cap: the run is done again as a new run, with
    /// only the model on this Mac, which has no price.
    public func carryOnOnThisMac(_ run: RunId) async {
        await carryOnHere?.press(RunAgainParams(run: run, onThisMac: true))
    }

    /// The owner pressed the composer's stop while a run works.
    public func stopRun(_ run: RunId) async {
        await stop?.press(SessionStopParams(session: session, run: run))
    }

    /// The owner left the chat. Nothing more is sent by itself.
    public func close() {
        timeline.close()
        sends?.leave()
        stop?.leave()
        carryOnHere?.leave()
        privacy.leave()
        model.leave()
    }

    /// Puts a message the service did not save back into the composer, unless
    /// the owner has started another since.
    private func takeBack() {
        guard let sends, let back = sends.givenBack else { return }
        if !hasDraft {
            draft = back.text
            images?.putBack(back.images)
            pickedSkill = pickedSkill ?? back.skill
        }
        sends.tookGivenBack()
    }
}

extension OpenChat: SkillPicking {}

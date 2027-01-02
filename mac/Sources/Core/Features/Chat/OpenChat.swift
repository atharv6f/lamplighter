// One chat as its page holds it while it is open: the reads of its
// timeline, the owner's sends on their way, its replies' formatted forms,
// the draft in the composer, the act that stops its run, and the endings the
// owner chose to leave as they are. The page is made from these and the
// store each time it draws.

import LinkRecords
import Observation
import Words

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
    /// The model of this chat, when the owner sets one for it.
    public let model: ChatModel
    /// How much its model thinks, and how long it answers.
    public let answering: ChatAnswering
    /// "Use for new chats", in the same menu.
    public let forNewChats: NewChatsPresses
    /// What follows a run that got no answer.
    public let afterNoAnswer: AfterNoAnswer
    /// The comments the owner writes on the artifacts beside it.
    public let comments: ChatComments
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
    /// The images and files the owner added and has not sent. Nil where no act can go.
    public var attachments: Attachments? { unsent.attachments }
    /// The chats, jobs and saved facts the owner linked and has not sent.
    public var links: DraftLinks { unsent.links }
    /// The chat its messages go to, for the list of what they can link.
    public var linksInto: SessionId? { session }
    /// How many times the owner asked for the list of modes from the chat's
    /// own rows. The mode's control opens its list at each.
    public private(set) var modeAsks = 0
    /// The runs whose ending the owner left as it is, with "Leave it".
    public private(set) var leftAlone: Set<RunId> = []

    /// The message the owner is changing. Nil when they change none.
    public private(set) var edit: MessageEdit?
    /// "Try again" under the newest answer, while its menu is open.
    public private(set) var again: AnswerAgain?
    /// The message whose earlier version of the chat the owner looks at. Nil
    /// for the newest version.
    public private(set) var version: ItemId?
    /// The message the owner last went to with the arrows, which stays in
    /// view. Nil once they went back to the latest.
    public private(set) var turnedTo: ItemId?

    private let unsent: ChatDraft
    /// The start that `begin` put into the draft last.
    @ObservationIgnored private var begun: String?
    @ObservationIgnored private let source: Source
    @ObservationIgnored private let acts: ActRunner?

    /// Opens the chat on a source, with what the owner had typed in it. A
    /// chat not opened before starts with `typed`.
    public init(session: SessionId, source: Source, acts: ActRunner?, typed: String = "") {
        self.session = session
        self.source = source
        self.acts = acts
        let timeline = ChatTimeline(session: session, loader: source.loader)
        self.timeline = timeline
        sends = acts.map { acts in
            ChatSends(session: session, acts: acts, store: source.store) {
                await timeline.readAgain()
            }
        }
        stop = acts?.control(for: Calls.sessionStop)
        carryOnHere = acts?.control(for: Calls.runAgain)
        let model = ChatModel(session: session, acts: acts, loader: source.loader) { pick in
            guard source.store.sessions[session]?.keptHere == true,
                let sources = source.loader.modelSources
            else { return nil }
            return paidModel(pick, sources)
        }
        self.model = model
        answering = ChatAnswering(session: session, acts: acts)
        forNewChats = NewChatsPresses(acts: acts, loader: source.loader)
        afterNoAnswer = AfterNoAnswer(acts: acts, model: model)
        unsent = acts?.draft(of: session, typed: typed) ?? ChatDraft(text: typed, attachments: nil)
        comments = ChatComments(
            session: session, acts: acts, loader: source.loader, unsent: unsent)
        comments.takeBack = { [unsent] text in
            guard !unsent.text.contains(where: { !$0.isWhitespace }) else { return false }
            unsent.text = text
            return true
        }
    }

    /// The page, from the store and the reads.
    public var page: ChatPage {
        chatPage(
            ChatInputs(
                session: session,
                sessionRead: source.loader.state(
                    Calls.sessionGet, SessionGetParams(session: session)),
                timelineRead: timeline.newest, sends: sends?.rows ?? [], leftAlone: leftAlone,
                waitsForModel: source.modelWait(of: session) != nil, version: version,
                comments: comments.rows),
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

    /// Whether the draft holds anything to send: words, an image, a file or a
    /// link.
    public var hasDraft: Bool {
        hasWords || attachments?.all.isEmpty == false || !links.all.isEmpty
    }

    /// Whether the draft can go now. A file still on its way, or one that
    /// did not come through, holds it.
    public var canSend: Bool {
        hasDraft && attachments?.allReady != false
    }

    /// Which things kept on this Mac the draft sends to a paid model, and
    /// whose that is. The page says so while it is written, and sending it is
    /// the owner's yes. Nil when it sends none.
    public var sendsOut: JobsLine? {
        source.loader.willBeSent(
            links.all, skill: pickedSkill, to: source.paidModel(of: session))
    }

    /// The same for the message the owner is changing.
    public var changeSendsOut: JobsLine? {
        source.loader.willBeSent(
            edit?.links ?? [], skill: edit?.skill, to: source.paidModel(of: session))
    }

    private var hasWords: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// The owner pressed Return, or the round button: the draft goes, and
    /// the composer empties at once. A text that saved nothing comes back
    /// into an empty composer.
    public func send() async {
        guard let sends, canSend else { return }
        if comments.takeTheNext, attachments?.all.isEmpty != false {
            return await sendComment()
        }
        let text = draft
        let skill = pickedSkill
        let added = attachments?.take() ?? []
        let sendOut = sendsOut != nil
        let lettingOut = source.loader.goesOut(skill, to: source.paidModel(of: session))
        let linked = links.take()
        draft = ""
        pickedSkill = nil
        await sends.send(
            text, skill: skill, attachments: added, links: linked, sendOut: sendOut,
            lettingOut: lettingOut)
        takeBack()
    }

    /// What the owner typed goes to the part they pressed, and not to the
    /// chat. A text that saved nothing comes back into an empty composer. A
    /// comment takes no skill, and one left here would go with the message
    /// after it.
    private func sendComment() async {
        let text = draft
        draft = ""
        pickedSkill = nil
        guard comments.answering != nil else { return await comments.send(text) }
        guard await !comments.reply(text) else { return }
        // No row holds a reply that was not saved, so its words go back, before
        // what was typed since.
        draft = draft.isEmpty ? text : text + "\n\n" + draft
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
        await ask(ChatWords.carryOnMessage)
    }

    /// The owner pressed a button beside the chat that asks for something in
    /// the app's own words: they go as the owner's message, and the draft
    /// stays as it is.
    public func ask(_ words: AppWords) async {
        await sends?.send(words.text)
        takeBack()
    }

    /// The owner sent words from the box of another page, or pressed a button that
    /// says them. What waits unsent in the chat's own composer stays there. It gives
    /// the words back when the service saved nothing.
    public func say(_ words: String) async -> String? {
        guard let sends else { return words }
        await sends.send(words)
        guard let back = sends.givenBack else { return nil }
        sends.tookGivenBack()
        return back.text
    }

    /// Starts the owner's next message with `start`, before what they typed
    /// already. It goes to the chat, not to a part they had pressed.
    public func begin(_ start: String) {
        comments.letGo()
        var typed = unsent.text
        // Two starts in one message would ask for two things.
        if let begun, typed.hasPrefix(begun) { typed.removeFirst(begun.count) }
        begun = start
        unsent.text = start + typed
    }

    /// The owner pressed a button of a page beside the chat. Its words go in
    /// the message box, after what the owner wrote there, and are not sent.
    /// They are for the chat, so they are no comment on a part of the page.
    /// The page is linked with them. That tells the model which page it was,
    /// and whether the words may come from outside, which the box can't.
    public func write(_ words: String, fromAPage page: Artifact) {
        links.add(DraftLink(page))
        guard !links.tooMany else { return }
        comments.letGo()
        draft = hasWords ? draft + "\n\n" + words : words
    }

    /// The owner pressed "Slides" or "Whiteboard" under "Make from this". The
    /// message links the artifact, so the chat can read it and the new one can be
    /// traced to it. Where that would send a kept artifact to a paid model, the
    /// message waits in the box instead, under the line that says so.
    public func make(_ type: ArtifactType, from shown: ShownArtifact) async {
        let artifact = shown.artifact, words = SendOutWords.make(type, from: shown.namedTab?.name)
        let link = DraftLink(artifact)
        guard source.loader.willBeSent([link], to: source.paidModel(of: session)) == nil else {
            return write(words, fromAPage: artifact)
        }
        await sends?.send(words, links: [link])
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

    /// The owner pressed the pencil under a message: it opens where it
    /// stands, as they wrote it. One they were changing before is left as it
    /// was.
    public func change(_ message: ItemId) {
        guard let acts, edit?.isSending != true, again?.isSending != true,
            let item = held(message)
        else { return }
        again = nil
        edit = edit(of: item, acts)
    }

    /// The message as it waits in the inbox. Nil once a run has read it.
    func waiting(_ message: ItemId) -> MessageItem? {
        source.store.waiting.map(\.message).first { $0.id == message }
    }

    /// The owner took a waiting message back to change it: it is in the message
    /// box again with all that went with it, before what they typed there since.
    func write(again message: MessageItem) {
        comments.letGo()
        let was = MessageEdit(
            message, since: nil,
            linked: source.loader.state(Calls.linkList, LinkListParams(session: session)).answer)
        draft = [was.text, draft].filter { !$0.isEmpty }.joined(separator: "\n\n")
        if let attachments { attachments.putBack(was.attachments + attachments.all) }
        let ids = Set(was.links.map(\.id))
        links.putBack(was.links + links.all.filter { !ids.contains($0.id) })
        pickedSkill = pickedSkill ?? was.skill
    }

    /// The owner pressed "Cancel" in the message's box.
    public func cancelChange() {
        guard edit?.isSending != true else { return }
        edit = nil
    }

    /// The owner pressed "Send" in the message's box. The changes made since
    /// are undone first, when the owner wants that. When not all of them can
    /// be, or the service saved nothing, the box is back with its words; if
    /// the message it was opened on is gone from the page, they go to the
    /// composer instead, after what is typed there.
    public func sendChange() async {
        guard let edit, edit.canSend else { return }
        // Only what the box says as they press is their yes.
        switch await sendInPlace(edit, sendOut: changeSendsOut != nil) {
        case .sent: self.edit = nil
        case .isBack: break
        case .isGone(let back):
            self.edit = nil
            if hasDraft { draft += "\n\n" + back.text } else { putBack(back) }
        }
    }

    /// The owner pressed "Try again" under the newest answer: its menu opens.
    /// It stays shut while a message is open to be changed, so that no words
    /// typed there are lost.
    public func openAgain(_ line: RunLine) {
        guard let acts, edit == nil, again?.isSending != true, let message = line.tryAgain,
            let item = held(message), let run = source.store.runs[line.run],
            let chat = source.store.sessions[session], let models = source.loader.modelSources
        else { return }
        let before = models.before(run, in: chat)
        let mostUsed = mostUsedModels(
            Array(source.store.sessions.values), models, besides: session)
        again = AnswerAgain(
            run: line.run, message: edit(of: item, acts), before: before,
            models: models.others(than: before, in: chat, mostUsed: mostUsed))
    }

    /// The menu closed with nothing sent.
    public func closeAgain() {
        guard again?.isSending != true else { return }
        again = nil
    }

    /// The owner picked a way in that menu. What would send out more than
    /// before asks first, and goes on `sendOutAgain`.
    public func tryAgain(_ way: AnswerWay) async {
        guard let again, !again.isSending, !asksFirst(way) else { return }
        await send(again, way, sendOut: false)
    }

    /// Asks in the open menu before an answer that would send out more than
    /// before. False when this one doesn't.
    public func asksFirst(_ way: AnswerWay) -> Bool {
        guard let again, let sends = sendsOut(again.message, again.once(way)) else { return false }
        again.ask(way, sends: sends)
        return true
    }

    /// The owner said yes to what the menu asked. Their yes is for the company
    /// it named, so when that is another by now, the menu asks again.
    public func sendOutAgain() async {
        guard let again, !again.isSending, let asked = again.asked else { return }
        if let sends = sendsOut(again.message, again.once(asked.way)), sends != asked.sends {
            return again.ask(asked.way, sends: sends)
        }
        await send(again, asked.way, sendOut: true)
    }

    private func send(_ again: AnswerAgain, _ way: AnswerWay, sendOut: Bool) async {
        switch await sendInPlace(again.message, sendOut: sendOut, once: again.once(way)) {
        case .sent, .isGone: self.again = nil
        case .isBack: again.takeBack()
        }
    }

    /// What this answer to the message sends to a paid model that was not
    /// sent there yet.
    private func sendsOut(_ message: MessageEdit, _ once: AnswerOnce) -> AnswerSendsOut? {
        let paid =
            once.model.map { source.loader.paidModel(own: $0) } ?? source.paidModel(of: session)
        guard let paid else { return nil }
        let isWholeChat = source.store.sessions[session]?.keptHere == true
        let linked = source.loader.willBeSent(message.links, skill: message.skill, to: paid)
        guard isWholeChat || linked != nil else { return nil }
        return AnswerSendsOut(paid: paid, isWholeChat: isWholeChat, linked: linked)
    }

    /// What became of a message sent in place of an earlier one.
    private enum InPlace {
        case sent
        /// Nothing was saved, and the earlier one still stands.
        case isBack
        /// Nothing was saved, and the earlier one is gone from the page.
        case isGone(GivenBack)
    }

    private func sendInPlace(_ edit: MessageEdit, sendOut: Bool, once: AnswerOnce? = nil) async
        -> InPlace
    {
        guard let sends else { return .isBack }
        edit.isSent()
        let paid =
            once?.model.map { source.loader.paidModel(own: $0) } ?? source.paidModel(of: session)
        let lettingOut = sendOut ? source.loader.goesOut(edit.skill, to: paid) : nil
        if let since = edit.since, await !since.undone() {
            edit.isBack(nil)
            return .isBack
        }
        version = nil
        guard
            let back = await sends.send(
                edit, sendOut: sendOut, lettingOut: lettingOut, once: once)
        else { return .sent }
        guard case .shown(let state) = page, state.rows.contains(where: { $0.shows(edit.message) })
        else { return .isGone(back) }
        edit.isBack(back.refusal)
        sends.saidRefusal()
        await source.loader.askAgain(of: edit.links)
        await source.loader.askAgain(of: edit.skill)
        await edit.since?.readAgain()
        return .isBack
    }

    private func edit(of item: MessageItem, _ acts: ActRunner) -> MessageEdit {
        MessageEdit(
            item, since: ChangesSince(item, in: session, loader: source.loader, acts: acts),
            linked: source.loader.state(Calls.linkList, LinkListParams(session: session)).answer)
    }

    /// The owner pressed an arrow under a changed message: the chat is shown
    /// as it was with that version of it, or as it is now for the newest.
    public func show(version message: ItemId) {
        guard edit?.isSending != true, again?.isSending != true else { return }
        edit = nil
        again = nil
        let items = source.store.timelines[session]?.items ?? []
        version = ChatVersions(items).isEarlier(message) ? message : nil
        turnedTo = message
    }

    /// The owner pressed "Back to the latest".
    public func showNewestVersion() {
        version = nil
        turnedTo = nil
    }

    /// Reads older pages until the message that a changed one stands in for
    /// is held, or a read fails.
    public func readToReplaced() async {
        while case .shown(let state) = page, state.missesReplaced, state.earlier,
            timeline.older == .none, !Task.isCancelled
        {
            await timeline.readOlder()
        }
    }

    private func held(_ message: ItemId) -> MessageItem? {
        for case .message(let item) in source.store.timelines[session]?.items ?? []
        where item.id == message {
            return item
        }
        return nil
    }

    /// The owner left the chat. Nothing more is sent by itself. A skill picked
    /// for a message they never wrote is let go, so it can't join another days later.
    public func close() {
        if !unsent.isWritten { pickedSkill = nil }
        timeline.close()
        sends?.leave()
        stop?.leave()
        carryOnHere?.leave()
        afterNoAnswer.leave()
        model.leave()
        answering.leave()
        forNewChats.leave()
        comments.leave()
    }

    /// Puts a message the service did not save back into the composer, unless
    /// the owner has started another since.
    private func takeBack() {
        guard let sends, let back = sends.givenBack else { return }
        if !hasDraft { putBack(back) }
        sends.tookGivenBack()
    }

    private func putBack(_ back: GivenBack) {
        draft = back.text
        attachments?.putBack(back.attachments)
        links.putBack(back.links)
        pickedSkill = pickedSkill ?? back.skill
    }
}

extension OpenChat: SkillPicking, LinkPicking {}

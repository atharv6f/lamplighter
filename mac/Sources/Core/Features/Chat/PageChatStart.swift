// The box at the foot of a page. What the owner sends starts a chat that knows
// where it was typed: on a job, a saved fact or a skill, or on one of
// Lamplighter's own pages. The app sends only what the thing is and its id, and
// the service looks up the rest. On most pages the answer comes over the box, so
// the owner stays where they are, and what they send next goes to the same chat
// until they close it. On the others the chat opens once the service saved it. A
// draft that did not go stays in the box.

import LinkRecords
import Observation

/// The thing whose page is open.
public enum PageThing: Sendable, Hashable {
    /// A job. The chat is about it.
    case job(JobId)
    /// A saved fact. The chat is about it.
    case fact(MemoryId)
    /// A skill, which is loaded for the first message.
    case skill(SkillName)

    /// What a message says it is about. Nil for a kind this app does not know.
    init?(_ about: OpenThing) {
        switch about.aboutKind {
        case .job: self = .job(JobId(rawValue: about.id))
        case .fact: self = .fact(MemoryId(rawValue: about.id))
        default: return nil
        }
    }

    /// Its page.
    public var page: Route {
        switch self {
        case .job(let id): .job(id)
        case .fact(let id): .memoryFact(id)
        case .skill(let name): .skill(name)
        }
    }

    /// The first message of a chat on the thing. `sendOut` is the owner's yes to
    /// send a thing kept on this Mac to a paid model.
    func start(_ text: String, sendOut: Bool) -> SessionStartParams {
        let yes: Bool? = sendOut ? true : nil
        return switch self {
        case .job(let id):
            SessionStartParams(
                text: text, about: OpenThing(aboutKind: .job, id: id.rawValue), sendOut: yes)
        case .fact(let id):
            SessionStartParams(
                text: text, about: OpenThing(aboutKind: .fact, id: id.rawValue), sendOut: yes)
        case .skill(let name):
            SessionStartParams(text: text, skill: name)
        }
    }
}

/// Where a box is: on a thing's page, on one of Lamplighter's own, in a folder.
struct PageBoxPlace: Hashable {
    let thing: PageThing?
    let page: BoxPage?
    let folder: FolderId?
}

/// The box at a page's foot, and the act that starts its chat.
@MainActor @Observable public final class PageChatStart {
    /// What the owner typed, after the words the box begins with.
    public var draft: String
    /// The thing the chat is on. Nil on a page that lists things, unless one is
    /// open in its place there.
    public var thing: PageThing?
    /// The chat whose answer stands over the box. Nil while none does.
    public private(set) var answer: OpenChat?
    /// The page the box is on, which the chat is about when it is on no thing.
    private let page: BoxPage?
    /// The folder the chat is filed in, on the page of one.
    private let folder: FolderId?
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    @ObservationIgnored private let navigation: Navigation
    /// Opens a chat over the box. Nil where the chat opens in its own page.
    @ObservationIgnored private let answersHere: (@MainActor (SessionId) -> OpenChat)?
    /// The words already in the box, which the owner may change or delete.
    private let beginning: String
    /// Where the page opened the box, by which its words are kept.
    private let place: PageBoxPlace
    @ObservationIgnored private let acts: ActRunner?

    /// The box of the page, on the source whose runner this is. It opens with
    /// `beginning` typed in it, so what is sent is always what the owner saw.
    /// `answersHere` opens the chat for the answer over the box.
    public init(
        on thing: PageThing?, page: BoxPage? = nil, in folder: FolderId? = nil,
        beginning: String = "", acts: ActRunner?, navigation: Navigation,
        answersHere: (@MainActor (SessionId) -> OpenChat)? = nil
    ) {
        self.thing = thing
        self.page = page
        self.answersHere = answersHere
        self.folder = folder
        self.beginning = beginning
        place = PageBoxPlace(thing: thing, page: page, folder: folder)
        self.acts = acts
        draft = acts?.pageDrafts[place] ?? beginning
        control = acts?.control(for: Calls.sessionStart)
        self.navigation = navigation
    }

    /// Whether there is a message to send: a draft with more than spaces, and
    /// more than the words the box began with.
    public var hasMessage: Bool {
        draft.contains { !$0.isWhitespace }
            && draft.filter { !$0.isWhitespace } != beginning.filter { !$0.isWhitespace }
    }

    /// Whether a press would send: there is a message, and no start is on its
    /// way.
    public var maySend: Bool {
        hasMessage && control?.state.isAtAnEnd == true
    }

    /// The run a press stops, while the chat over the box works.
    public var stops: RunId? {
        guard case .shown(let state)? = answer?.page else { return nil }
        return state.composer.stops
    }

    /// Opens with the answer of a chat over the box, as a picture shows it.
    public func show(_ session: SessionId) {
        answer = answersHere?(session)
    }

    /// Sends the draft: to the chat over the box, or to the one the page is about,
    /// such as that of a job's result, which then stands over the box. Without one
    /// it is the first message of a new chat, on the thing if the page has one.
    /// `sendOut` says that the page told the owner that the thing goes to a paid
    /// model.
    public func send(sendOut: Bool, to chat: SessionId? = nil) async {
        guard let control, maySend else { return }
        if answer == nil, let chat { show(chat) }
        if let answer { return await goOn(in: answer) }
        await control.press(firstMessage(sendOut: sendOut))
        openIfStarted()
    }

    private func firstMessage(sendOut: Bool) -> SessionStartParams {
        if let thing { return thing.start(draft, sendOut: sendOut) }
        let about = page.map { OpenThing(aboutKind: .page, id: $0.rawValue) }
        return SessionStartParams(text: draft, folder: folder, about: about)
    }

    /// Sends the draft to the chat over the box. A text that saved nothing
    /// comes back, before what the owner typed meanwhile.
    private func goOn(in chat: OpenChat) async {
        let typed = draft
        draft = ""
        guard let back = await chat.say(typed) else { return }
        draft = draft.isEmpty ? back : back + "\n\n" + draft
    }

    /// The owner closed the answer over the box. Its chat stays in the list.
    public func closeAnswer() {
        guard let answer else { return }
        answer.close()
        self.answer = nil
        if draft.isEmpty { draft = beginning }
    }

    /// The owner pressed "Open as a chat".
    public func openAnswer() {
        guard let session = answer?.session else { return }
        closeAnswer()
        navigation.open(.chat(session))
    }

    /// The owner left the page. Nothing more is sent by itself.
    /// Words that no model could answer yet are kept: the owner goes to choose
    /// one and comes back to send them.
    public func leave() {
        acts?.pageDrafts[place] = hasMessage && needsModel ? draft : nil
        control?.leave()
        closeAnswer()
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

    private var needsModel: Bool {
        guard case .refused(let refusal)? = control?.state else { return false }
        return refusedAfter(refusal).needsModel
    }

    /// Once the service saved the chat: empties the box and opens the chat. A
    /// refusal that says it saved it anyway, such as with the model on this Mac
    /// down, names no chat to open, and a second press would start a second one.
    private func openIfStarted() {
        if case .refused(let refused)? = control?.state, refused.refusal?.effect == .done {
            draft = beginning
            return
        }
        guard let started = control?.result else { return }
        guard let answersHere else {
            draft = beginning
            navigation.open(.chat(started.session.id))
            return
        }
        draft = ""
        answer = answersHere(started.session.id)
    }
}

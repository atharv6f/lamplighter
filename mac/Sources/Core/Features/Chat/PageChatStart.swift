// The box at the foot of a page. On the page of a job, a saved fact or a skill
// what the owner sends starts a chat on that thing: the app sends only what the
// thing is and its id, and the service looks up the rest. On a page that lists
// them it starts a chat like any other. The chat opens once the service saved
// it, and a draft that did not go stays in the box.

import LinkRecords
import Observation

/// The thing whose page is open.
public enum PageThing: Sendable, Equatable {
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

/// The box at a page's foot, and the act that starts its chat.
@MainActor @Observable public final class PageChatStart {
    /// What the owner typed, after the words the box begins with.
    public var draft: String
    /// The thing the chat is on. Nil on a page that lists things, unless one is
    /// open in its place there.
    public var thing: PageThing?
    /// The folder the chat is filed in, on the page of one.
    private let folder: FolderId?
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    @ObservationIgnored private let navigation: Navigation
    /// The words already in the box, which the owner may change or delete.
    private let beginning: String

    /// The box of the page, on the source whose runner this is. It opens with
    /// `beginning` typed in it, so what is sent is always what the owner saw.
    public init(
        on thing: PageThing?, in folder: FolderId? = nil, beginning: String = "",
        acts: ActRunner?, navigation: Navigation
    ) {
        self.thing = thing
        self.folder = folder
        self.beginning = beginning
        draft = beginning
        control = acts?.control(for: Calls.sessionStart)
        self.navigation = navigation
    }

    /// Whether there is a message to send: a draft with more than spaces, and
    /// more than the words the box began with.
    public var hasMessage: Bool {
        draft.contains { !$0.isWhitespace }
            && draft.filter { !$0.isWhitespace } != beginning.filter { !$0.isWhitespace }
    }

    /// Sends the draft as the first message of a new chat, on the thing if the
    /// page has one, and opens the chat once the service saved it. `sendOut`
    /// says that the page told the owner that the thing goes to a paid model.
    public func send(sendOut: Bool = false) async {
        guard let control, hasMessage else { return }
        await control.press(
            thing?.start(draft, sendOut: sendOut)
                ?? SessionStartParams(text: draft, folder: folder))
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
        draft = beginning
        navigation.open(.chat(started.session.id))
    }
}

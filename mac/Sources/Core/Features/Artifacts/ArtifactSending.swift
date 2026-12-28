// Sending an artifact out while it is open: the places it can go, the press, and
// the one step that stands over its page. Nothing leaves the Mac by a press here.
// The service makes the copy and asks, with the same card as for any other send.

import Foundation
import LinkRecords
import Observation
import Words

/// The act that hands a copy over.
public typealias SendControl = ActControl<ArtifactSendParams, ArtifactSendReturns>

/// A place a copy of an artifact can go, as the menu shows it.
public struct SendOffer: Sendable, Equatable, Identifiable {
    /// The place.
    public let place: SendPlace
    /// What the menu calls it.
    public let title: AppWords
    /// The place, once in a menu.
    public var id: String { place.rawValue }

    /// The places an artifact of this type can go, in the menu's order.
    public static func offers(for type: ArtifactType) -> [SendOffer] {
        [SendPlace.googleDrive, .notion, .gmail].compactMap { place in
            SendOutWords.name(of: place, for: type).map { SendOffer(place: place, title: $0) }
        }
    }
}

/// What stands over the page while a copy is on its way.
public enum SendStep: Sendable, Equatable {
    /// The owner says who the email goes to.
    case whoTo
    /// The place's app isn't connected.
    case needsApp(AppNeeded)
    /// The press is on its way, or came to nothing. Its control says which.
    case pressed
    /// The copy's question, for the owner's yes.
    case asking(Question)
    /// How far the copy is.
    case copy(ArtifactSend)
}

/// The sending of one artifact, while it is open.
@MainActor @Observable public final class ArtifactSending {
    /// The read of the copies made of it, which its panel holds.
    public let read: ArtifactSendsParams
    /// The place the owner pressed and is not done with.
    public private(set) var place: SendPlace?
    /// The press. Nil before one.
    public private(set) var press: SendControl?
    /// What the owner typed for who an email goes to.
    public var typedPeople = ""
    /// The addresses in it, once the owner went on from them.
    private var people: [String]?
    /// Whether the service said that no account of the app can take the copy.
    private var saidNoAccount = false
    /// The copies made while the artifact is open.
    private var madeHere: Set<SendId> = []
    /// The copies whose line the owner closed.
    private var closed: Set<SendId> = []

    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner

    /// The sending of an artifact of a source.
    public init(of artifact: ArtifactId, loader: ReadLoader, acts: ActRunner) {
        read = ArtifactSendsParams(artifact: artifact)
        self.loader = loader
        self.acts = acts
    }

    /// The step over the page. `asked` are the questions open now.
    public func step(asked: [QuestionId: Question]) -> SendStep? {
        if let place {
            if press != nil, !saidNoAccount { return .pressed }
            if let app = needed(by: place) { return .needsApp(app) }
            return place == .gmail && people == nil ? .whoTo : .pressed
        }
        guard let copy = shownCopy else { return nil }
        let question = asked.values.first { $0.session == copy.session }
        return question.map(SendStep.asking) ?? .copy(copy)
    }

    /// The newest copy, while it says something: it isn't settled, it is there to
    /// be opened, or it was made while the artifact is open.
    private var shownCopy: ArtifactSend? {
        guard let newest = loader.newestAnswer(Calls.artifactSends, read)?.sends.first,
            !closed.contains(newest.id)
        else { return nil }
        let isThere = newest.state == .sent && newest.link != nil
        let isSettled = [.sent, .notSent, .takenBack].contains(newest.state)
        return madeHere.contains(newest.id) || isThere || !isSettled ? newest : nil
    }

    /// The app to connect before a copy can go to a place. Nil when an account of
    /// it is ready, and while the accounts are not known, when the service says.
    private func needed(by place: SendPlace) -> AppNeeded? {
        guard let service = Self.service(of: place), let title = SendOutWords.app(place)
        else { return nil }
        let app = AppNeeded(service: service, title: title)
        if saidNoAccount { return app }
        let listed = loader.newestAnswer(Calls.connectorList, ConnectorListParams())
        guard let listed else { return nil }
        return listed.connectors.contains { $0.service == service && $0.state == .ready }
            ? nil : app
    }

    private static func service(of place: SendPlace) -> String? {
        switch place {
        case .googleDrive: "drive"
        case .notion: "notion"
        case .gmail: "gmail"
        default: nil
        }
    }

    /// The accounts of the app that is needed, by which its panel sees one come.
    public var accountsReady: Set<String> {
        guard let place, let service = Self.service(of: place) else { return [] }
        let listed = loader.newestAnswer(Calls.connectorList, ConnectorListParams())
        return Set(
            (listed?.connectors ?? []).filter { $0.service == service && $0.state == .ready }
                .map { $0.server + $0.toolsHash.rawValue })
    }

    /// The owner pressed a place in the menu.
    public func start(_ place: SendPlace, version: Int) async {
        guard press?.state.isAtAnEnd != false else { return }
        leave()
        self.place = place
        await goOn(version: version)
    }

    /// An account of the app became ready: the copy the owner pressed for goes on.
    public func accountCame(version: Int) async {
        guard place != nil else { return }
        saidNoAccount = false
        await goOn(version: version)
    }

    /// What is typed for who an email goes to that is no address. Nil when each is.
    public var notAnAddress: String? {
        Self.addresses(in: typedPeople).first { !isAddress($0) }
    }

    /// Whether the owner can go on from who an email goes to.
    public var hasPeople: Bool {
        notAnAddress == nil && !Self.addresses(in: typedPeople).isEmpty
    }

    /// The owner said who the email goes to.
    public func goOn(toPeopleFor version: Int) async {
        guard hasPeople else { return }
        people = Self.addresses(in: typedPeople)
        await goOn(version: version)
    }

    /// Hands the copy over, once nothing is missing.
    private func goOn(version: Int) async {
        guard let place, needed(by: place) == nil, place != .gmail || people != nil,
            press?.state.isAtAnEnd != false
        else { return }
        let control = acts.control(for: Calls.artifactSend)
        press = control
        await control.press(
            ArtifactSendParams(
                artifact: read.artifact, version: version, place: place, people: people))
        await came(of: control)
    }

    /// The owner pressed "Try again" on a press with no answer.
    public func tryAgain() async {
        guard let press else { return }
        await press.tryAgain()
        await came(of: press)
    }

    private func came(of control: SendControl) async {
        guard control === press else { return }
        if case .refused(let refusal) = control.state, refusal.refusal?.reason == "no_account" {
            press = nil
            saidNoAccount = true
            return
        }
        guard case .done = control.state, let made = control.result else { return }
        madeHere.insert(made.send)
        await readAgain()
        guard control === press else { return }
        leave()
    }

    /// Reads the copies again: one was made or taken back.
    public func readAgain() async {
        await loader.tryAgain(Calls.artifactSends, read)
    }

    /// The owner left the send before anything was asked.
    public func leave() {
        press?.leave()
        press = nil
        place = nil
        people = nil
        saidNoAccount = false
        typedPeople = ""
    }

    /// The owner closed the line of a copy.
    public func close(_ copy: ArtifactSend) {
        closed.insert(copy.id)
    }

    private static func addresses(in typed: String) -> [String] {
        typed.split { $0 == "," || $0 == ";" || $0.isWhitespace }.map(String.init)
    }
}

/// Whether the text can be an email address. The service and Gmail look at it again.
private func isAddress(_ text: String) -> Bool {
    text.wholeMatch(of: /[^@<>"]+@[^@<>".]+(\.[^@<>".]+)+/) != nil
}

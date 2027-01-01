// Sending an artifact out while it is open: the places it can go, the press, and
// the one step that stands over its page. Nothing leaves the Mac by a press here.
// The service makes the copy and asks, with the same card as for any other send.

import Foundation
import LinkRecords
import Observation
import Ports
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
        named([.googleDrive, .notion, .gmail], for: type)
    }

    /// The apps on this Mac that open a document.
    public static func opening(_ apps: [DocumentApp]) -> [SendOffer] {
        named(apps.map(\.place), for: .document)
    }

    /// The places that these copies are in.
    public static func offers(in copies: [ArtifactSend], for type: ArtifactType) -> [SendOffer] {
        named(copies.map(\.place), for: type)
    }

    private static func named(_ places: [SendPlace], for type: ArtifactType) -> [SendOffer] {
        places.compactMap { place in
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
    /// The tab that was shown then, which is what goes.
    private var tab: PartId?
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
    /// What a button on the page proposes to do in `place`. Nil for a copy.
    private var proposal: Proposal?
    /// The page's script, which waits to hear whether that was done.
    private var page: Waiting?
    /// An older copy that the owner went back to.
    private var wentBackTo: SendId?

    /// Whether the app on this Mac did not open the copy made for it.
    public private(set) var couldNotOpen = false

    @ObservationIgnored private let tabs: ArtifactTabs
    /// What is proposed, as JSON text, and the page's version that did.
    private struct Proposal {
        let form: String
        let version: Int
    }

    /// A page that waits, and the copy it waits for once there is one.
    private struct Waiting {
        /// The tab it is in.
        let tab: PartId?
        var send: SendId?
        let tell: CheckedContinuation<PageAnswer, Never>
    }

    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner
    @ObservationIgnored private let apps: (any DocumentApps)?

    /// The sending of an artifact of a source, one tab at a time. `apps` are Word
    /// and Pages.
    public init(
        of tabs: ArtifactTabs, loader: ReadLoader, acts: ActRunner,
        apps: (any DocumentApps)? = nil
    ) {
        self.apps = apps
        read = ArtifactSendsParams(artifact: tabs.artifact)
        self.tabs = tabs
        self.loader = loader
        self.acts = acts
    }

    /// The step over the page. `asked` are the questions open now.
    public func step(asked: [QuestionId: Question]) -> SendStep? {
        if let place = placeHere {
            if press != nil, !saidNoAccount { return .pressed }
            if let app = needed(by: place) { return .needsApp(app) }
            return isMissingPeople ? .whoTo : .pressed
        }
        guard let copy = shownCopy else { return nil }
        // One that is only opened on this Mac has no session, and asks nothing.
        let question = copy.session.flatMap { its in asked.values.first { $0.session == its } }
        return question.map(SendStep.asking) ?? .copy(copy)
    }

    /// The place, while the tab that goes there is shown.
    public var placeHere: SendPlace? { tab == tabs.chosen ? place : nil }

    /// The copy whose line stands over the page: the one the owner went back to, or
    /// the newest, while it says something. It isn't settled, it is there to be
    /// opened, or it was made while the artifact is open.
    public var shownCopy: ArtifactSend? {
        let older = copies.first { $0.id == wentBackTo }
        guard let copy = older ?? copies.first, !closed.contains(copy.id) else { return nil }
        let isThere = copy.state == .sent && (copy.link != nil || copy.file != nil)
        let isSettled = [.sent, .notSent, .takenBack].contains(copy.state)
        return madeHere.contains(copy.id) || isThere || !isSettled ? copy : nil
    }

    /// Whether what is on its way is a page's proposal, and no copy.
    public var isProposal: Bool { proposal != nil }

    private var isMissingPeople: Bool { place == .gmail && people == nil && !isProposal }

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
        case .calendar: "calendar"
        case .slack: "slack"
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
        // One on its way from another tab isn't on the screen, so it stops nothing.
        guard placeHere == nil || press?.state.isAtAnEnd != false else { return }
        leave()
        couldNotOpen = false
        if await openedAgain(in: place, version: version) { return }
        self.place = place
        tab = tabs.chosen
        await goOn(version: version)
    }

    /// A button on the page in this tab proposes something. The service asks the
    /// owner, and the page hears whether it was done once nothing more can come of it.
    public func propose(
        _ place: SendPlace, _ form: String, in itsTab: PartId?, version: Int
    ) async -> PageAnswer {
        // The owner went to another tab meanwhile, where the question isn't about
        // anything they see.
        guard itsTab == tabs.chosen else { return .done("false") }
        guard placeHere == nil, page == nil || page?.tab != itsTab else {
            return .refused(MadePageWords.actsOneAtATime.text)
        }
        // Only one page is open at a time, so one of another tab waits no more.
        leave()
        pageClosed()
        self.place = place
        tab = itsTab
        proposal = Proposal(form: form, version: version)
        return await withCheckedContinuation { continuation in
            page = Waiting(tab: itsTab, tell: continuation)
            Task { await goOn(version: version) }
        }
    }

    /// Tells the page that waits what came of it, once the service says so. A
    /// change nobody can tell of wasn't done, as far as the page knows: the owner
    /// reads the rest over the page.
    public func tellThePage() {
        guard let its = page?.send, let made = ofEveryTab.first(where: { $0.id == its }) else {
            return
        }
        switch made.state {
        case .sent, .takenBack: answerThePage(.done("true"))
        case .notSent, .unknown: answerThePage(.done("false"))
        default: break
        }
    }

    /// Whether the page's last press still waits for the owner. Until then the page
    /// takes no presses.
    public var isAskingForThePage: Bool {
        if isProposal, placeHere != nil { return true }
        guard let state = shownCopy?.state else { return false }
        return [.starting, .asking].contains(state)
    }

    /// The refusals of a proposal that only who wrote the page can mend.
    private static let forThePage = ["bad_change", "run_open", "bad_request", "too_large"]

    /// The page is gone from the screen, and nobody waits any more.
    public func pageClosed() { answerThePage(.done("false")) }

    private func answerThePage(_ answer: PageAnswer) {
        let waited = page
        page = nil
        waited?.tell.resume(returning: answer)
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
        guard let place, needed(by: place) == nil, !isMissingPeople,
            press?.state.isAtAnEnd != false
        else { return }
        let control = acts.control(for: Calls.artifactSend)
        press = control
        await control.press(
            ArtifactSendParams(
                artifact: read.artifact, version: proposal?.version ?? version, place: place,
                people: people, tab: tab, what: proposal?.form))
        await came(of: control)
    }

    /// The owner pressed "Try again" on a press with no answer.
    public func tryAgain() async {
        guard let press else { return }
        await press.tryAgain()
        await came(of: press)
    }

    /// The press came to an end by itself, as when its answer was late or the link
    /// came back.
    public func pressChanged() async {
        if let press { await came(of: press) }
    }

    /// Goes on from a press that came to an end. Two can hear of the same end, and
    /// only the first does something.
    private func came(of control: SendControl) async {
        guard control === press else { return }
        if case .refused(let refusal) = control.state, refusal.refusal?.reason == "no_account" {
            press = nil
            saidNoAccount = true
            return
        }
        if isProposal, case .refused(let refused) = control.state,
            let refusal = refused.refusal, Self.forThePage.contains(refusal.reason)
        {
            // It is for whoever wrote the page, and the owner can do nothing.
            answerThePage(.refused(refusal.message.text))
            return leave()
        }
        guard case .done = control.state, let made = control.result,
            madeHere.insert(made.send).inserted
        else { return }
        page?.send = made.send
        wentBackTo = nil
        await readAgain()
        await open(made.send)
        guard control === press else { return }
        leave()
        tellThePage()
    }

    /// Opens the copy made for an app on this Mac, once its file is there.
    private func open(_ made: SendId) async {
        guard let copy = ofEveryTab.first(where: { $0.id == made }), let opened = Self.opened(copy),
            let app = DocumentApp(copy.place), let apps
        else { return }
        guard let data = await file(of: made), await apps.put(data, as: opened),
            await apps.open(opened, in: app) == .opened
        else {
            couldNotOpen = true
            return
        }
    }

    /// Opens the copy there is, when it is of this very version. A second copy
    /// beside it would leave the owner with two of the same.
    private func openedAgain(in place: SendPlace, version: Int) async -> Bool {
        guard let copy = copies.first(where: { $0.place == place }), copy.version == version,
            // What the owner left out is still in that file.
            copy.file?.settled == false,
            let opened = Self.opened(copy), let app = DocumentApp(place), let apps,
            await apps.open(opened, in: app) == .opened
        else { return false }
        goBack(to: copy)
        return true
    }

    /// The owner went back to a copy: its line stands over the page again.
    public func goBack(to copy: ArtifactSend) {
        closed.remove(copy.id)
        madeHere.insert(copy.id)
        wentBackTo = copy.id
    }

    private static func opened(_ copy: ArtifactSend) -> OpenedCopy? {
        copy.file.map { OpenedCopy(id: copy.id.rawValue, name: $0.name) }
    }

    private func file(of made: SendId) async -> Data? {
        var data = Data()
        while true {
            let params = ArtifactSentFileParams(send: made, offset: data.count)
            guard case .answered(let piece) = await loader.readOnce(Calls.artifactSentFile, params),
                let more = Data(base64Encoded: piece.base64)
            else { return nil }
            data += more
            guard let next = piece.nextOffset else { return data }
            // A piece that brings nothing would be asked for again for ever.
            guard next == data.count, !more.isEmpty else { return nil }
        }
    }

    /// The copies made so far of the tab shown, the newest first.
    public var copies: [ArtifactSend] { ofEveryTab.filter(tabs.isShown) }

    private var ofEveryTab: [ArtifactSend] {
        loader.newestAnswer(Calls.artifactSends, read)?.sends ?? []
    }

    /// Reads the copies again: one was made or taken back.
    public func readAgain() async {
        await loader.tryAgain(Calls.artifactSends, read)
    }

    /// The owner left the send before anything was asked.
    public func leave() {
        // Nobody knows whether the service has it, so the page isn't told "no".
        let isUnsure = [.notConfirmed, .ended(.forgotten)].contains(press?.state)
        press?.leave()
        press = nil
        place = nil
        tab = nil
        proposal = nil
        people = nil
        saidNoAccount = false
        typedPeople = ""
        guard page?.send == nil else { return }
        answerThePage(isUnsure ? .refused(ActWords.notConfirmed.text + ".") : .done("false"))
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

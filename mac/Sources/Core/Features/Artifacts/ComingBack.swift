// Changes made to a copy in Google Docs, Word or Pages: looking for them, and
// taking in the ones the owner picks. The owner's own text stays until they do.

import Foundation
import LinkRecords
import Observation
import Ports
import Words

/// The act that takes changes in, or lets them go.
public typealias SettleControl = ActControl<ArtifactSettleParams, ArtifactSettleReturns>

/// Why a copy could not be looked at.
public enum LookTrouble: Sendable, Equatable {
    /// The app says it.
    case app(AppWords)
    /// The service says it.
    case service(MarkedText)
}

/// The changes that came back to one artifact, while it is open.
@MainActor @Observable public final class ComingBack {
    /// What there is to show.
    public enum State: Sendable, Equatable {
        /// Nothing.
        case quiet
        /// The owner pressed to look, and it takes a moment.
        case looking
        /// The owner pressed to look, and nothing was changed there. `shownOnly`
        /// says that a chart or a diagram was, which stays there.
        case nothingNew(shownOnly: Bool)
        /// The owner pressed to look, and it did not work.
        case trouble(LookTrouble)
        /// These changes, for the owner to pick from.
        case changed(ArtifactSend, CameBack)
    }

    /// What there is to show.
    public private(set) var state = State.quiet
    /// The copy that the owner pressed to look at last.
    public private(set) var lookedInto: SendId?
    /// The ids of the changes that are picked.
    public private(set) var picked: Set<String> = []
    /// The press that settles them. Nil before one.
    public private(set) var press: SettleControl?

    /// The look that goes on, by its number. Nil when none does.
    @ObservationIgnored private var going: Int?
    /// The copies it looks at, when it is one by itself.
    @ObservationIgnored private var lookedAt: [SendId]?
    @ObservationIgnored private var looks = 0
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner
    @ObservationIgnored private let apps: (any DocumentApps)?
    @ObservationIgnored private let ids: any IdSource

    /// The changes that come back through a source. `apps` are Word and Pages.
    public init(
        loader: ReadLoader, acts: ActRunner, apps: (any DocumentApps)?, ids: any IdSource
    ) {
        self.loader = loader
        self.acts = acts
        self.apps = apps
        self.ids = ids
    }

    /// Looks by itself, as when the artifact is opened or the owner comes back to
    /// the app. Pages is left out: asking it needs a press. What goes wrong is said
    /// only after a press.
    public func look(at copies: [ArtifactSend]) async {
        // One of another tab gives way to this one.
        let these = copies.map(\.id)
        guard going == nil || lookedAt.map({ $0 != these }) == true, mayLook else { return }
        let look = begin(at: these)
        defer { end(look) }
        var allRead = true
        for place in [SendPlace.googleDrive, .word] {
            guard let copy = copies.first(where: { $0.place == place }), comesBack(copy) else {
                continue
            }
            let answer = await came(from: copy)
            guard going == look, mayLook else { return }
            switch answer {
            case .success(let came?) where !came.changes.isEmpty:
                show(came, of: copy)
                return
            case .success: continue
            case .failure: allRead = false
            }
        }
        // A copy that could not be read takes no list away.
        if allRead, case .changed = state { state = .quiet }
    }

    /// The owner pressed to look at one copy. A look by itself that still goes on
    /// is let go, so that no press is lost.
    public func look(into copy: ArtifactSend) async {
        guard state != .looking, mayLook else { return }
        let look = begin()
        defer { end(look) }
        lookedInto = copy.id
        state = .looking
        let answer = await came(from: copy)
        // The owner may have closed the line before the answer.
        guard going == look else { return }
        switch answer {
        case .failure(let failed): state = .trouble(failed.trouble)
        case .success(let came):
            guard let came, !came.changes.isEmpty else {
                state = .nothingNew(shownOnly: came?.shownOnly == true)
                return
            }
            show(came, of: copy)
        }
    }

    /// Not while a press is on its way: the list it is of must stay.
    private var mayLook: Bool { press?.state.isAtAnEnd != false }

    private func begin(at copies: [SendId]? = nil) -> Int {
        looks += 1
        lookedAt = copies
        going = looks
        return looks
    }

    private func end(_ look: Int) {
        if going == look { going = nil }
    }

    /// Whether changes to the copy come back.
    public func comesBack(_ copy: ArtifactSend) -> Bool {
        copy.state == .sent && copy.file != nil && (copy.place == .googleDrive || apps != nil)
    }

    /// The newest copy in each app whose changes come back, the newest first.
    public func comingBack(of copies: [ArtifactSend]) -> [ArtifactSend] {
        var places: Set<SendPlace> = []
        return copies.filter { comesBack($0) && places.insert($0.place).inserted }
    }

    private func show(_ came: CameBack, of copy: ArtifactSend) {
        if case .changed(let shown, let before) = state, shown.id == copy.id,
            before.version == came.version, before.changes == came.changes
        {
            // The same again, so what the owner picked stays picked. The file itself
            // may have other bytes: Google makes it anew at each look.
            return
        }
        press = nil
        // One that would undo a change made here is the owner's to pick.
        picked = Set(came.changes.filter { !$0.both }.map(\.id))
        state = .changed(copy, came)
    }

    /// The owner picked a change, or took it back.
    public func turn(_ change: CameBackChange) {
        if picked.remove(change.id) == nil { picked.insert(change.id) }
    }

    /// Takes the picked changes in. True once it is done.
    public func takeIn() async -> Bool { await settle(taking: picked) }

    /// Lets all of them go. They stay in the copy, and are not shown again.
    public func leaveOut() async -> Bool { await settle(taking: []) }

    private func settle(taking: Set<String>) async -> Bool {
        guard case .changed(let copy, let came) = state, press?.state.isAtAnEnd != false else {
            return false
        }
        let control = acts.control(for: Calls.artifactSettle)
        press = control
        await control.press(
            ArtifactSettleParams(
                send: copy.id, file: came.blob.id, version: came.version,
                take: came.changes.map(\.id).filter(taking.contains)))
        return ended(control)
    }

    /// The owner pressed "Try again" on a press with no answer.
    public func tryAgain() async -> Bool {
        guard let press else { return false }
        await press.tryAgain()
        return ended(press)
    }

    private func ended(_ control: SettleControl) -> Bool {
        guard case .done = control.state else { return false }
        press = nil
        state = .quiet
        return true
    }

    /// The owner closed what a look said.
    public func close() {
        guard mayLook else { return }
        going = nil
        press = nil
        state = .quiet
    }

    // MARK: - The copy as it is there

    private struct Failed: Error { let trouble: LookTrouble }

    /// Gives what is new in the copy. Nil when its file is the one agreed on.
    private func came(from copy: ArtifactSend) async -> Result<CameBack?, Failed> {
        guard let file = copy.file else { return .success(nil) }
        guard let app = DocumentApp(copy.place) else { return await compared(copy, with: nil) }
        guard let apps else { return .failure(Failed(trouble: .app(SendOutWords.notRead))) }
        switch await apps.now(OpenedCopy(id: copy.id.rawValue, name: file.name), in: app) {
        case .file(let bytes):
            guard bytes.sha256 != file.blob.id else { return .success(nil) }
            switch await added(bytes.data, named: file.name) {
            case .success(let added): return await compared(copy, with: added)
            case .failure(let failed): return .failure(failed)
            }
        case .notOpen: return .failure(Failed(trouble: .app(SendOutWords.notOpen)))
        case .severalOpen: return .failure(Failed(trouble: .app(SendOutWords.severalOpen)))
        case .notAllowed: return .failure(Failed(trouble: .app(SendOutWords.notAllowed)))
        case .failed: return .failure(Failed(trouble: .app(SendOutWords.notRead)))
        }
    }

    private func compared(_ copy: ArtifactSend, with file: String?) async
        -> Result<CameBack?, Failed>
    {
        let params = ArtifactCameBackParams(send: copy.id, file: file)
        return switch await loader.readOnce(Calls.artifactCameBack, params) {
        case .answered(let answer): .success(answer.came)
        case .refused(let refusal): .failure(Failed(trouble: .service(refusal.message)))
        case .noAnswer, .notDecoded, .notLinked:
            .failure(Failed(trouble: .app(SendOutWords.notRead)))
        }
    }

    /// Gives the service the file, in pieces, and gives its id there.
    private func added(_ data: Data, named name: String) async -> Result<String, Failed> {
        let upload = ids.newId()
        var offset = 0
        repeat {
            let piece = data.dropFirst(offset).prefix(Limits.attachmentPieceBytes)
            let params = FileAddParams(
                upload: upload, name: name, size: data.count, offset: offset,
                base64: piece.base64EncodedString())
            switch await loader.readOnce(Calls.fileAdd, params) {
            case .answered(let answer):
                if let file = answer.file { return .success(file.blob.id) }
                // A service that takes nothing is not asked for ever.
                guard answer.received > offset else {
                    return .failure(Failed(trouble: .app(SendOutWords.notRead)))
                }
                offset = answer.received
            case .refused(let refusal):
                return .failure(Failed(trouble: .service(refusal.message)))
            case .noAnswer, .notDecoded, .notLinked:
                return .failure(Failed(trouble: .app(SendOutWords.notRead)))
            }
        } while offset < data.count
        return .failure(Failed(trouble: .app(SendOutWords.notRead)))
    }
}

extension DocumentApp {
    /// The app a copy was opened in. Nil for one that went out of this Mac.
    init?(_ place: SendPlace) {
        switch place {
        case .word: self = .word
        case .pages: self = .pages
        default: return nil
        }
    }

    /// The place of a copy opened in it.
    var place: SendPlace { self == .word ? .word : .pages }
}

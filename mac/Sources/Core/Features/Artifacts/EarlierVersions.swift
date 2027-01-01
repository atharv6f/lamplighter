// The earlier versions of an artifact that is open: the list of them, the one
// that is looked at, and putting that one back.

import Foundation
import LinkRecords
import Observation
import Words

/// The act that puts an earlier version back.
public typealias GoBackControl = ActControl<ArtifactGoBackParams, ArtifactGoBackReturns>

/// The earlier versions of one artifact, while it is open.
@MainActor @Observable public final class EarlierVersions {
    /// What the menu shows.
    public enum List: Sendable, Equatable {
        /// They are being read.
        case reading
        /// They couldn't be read.
        case couldNotRead
        /// The versions, the newest first.
        case listed([VersionRow])
    }

    /// The earlier version that is looked at.
    public struct Shown: Sendable {
        /// Which it is.
        public let version: ArtifactVersion
        /// Its tabs, read like the newest one's.
        public let tabs: ArtifactTabs
        /// Puts it back. Nil on a source that only reads.
        public let goingBack: GoBackControl?
    }

    /// The read of the list, which the menu holds, and the page of an earlier
    /// version.
    public let read: ArtifactVersionsParams
    /// The earlier version on the screen. Nil while it is the newest.
    public private(set) var shown: Shown?
    /// Whether the version put back is being read, which takes seconds for a
    /// large sheet. The earlier one stays on the screen meanwhile.
    public private(set) var isComingBack = false
    /// The newest version when the owner last saw what there is. Going back is
    /// asked against it, so what was changed since is not passed over unseen.
    @ObservationIgnored private var newestSeen = 0

    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?
    /// The tab that is shown of the newest version.
    @ObservationIgnored private let tab: @MainActor () -> PartId?
    /// Reads the artifact again.
    @ObservationIgnored private let readAgain: @MainActor () async -> Void

    /// The versions of an artifact of a source.
    public init(
        of artifact: ArtifactId, loader: ReadLoader, acts: ActRunner?,
        tab: @escaping @MainActor () -> PartId? = { nil },
        readAgain: @escaping @MainActor () async -> Void
    ) {
        read = ArtifactVersionsParams(artifact: artifact)
        self.loader = loader
        self.acts = acts
        self.tab = tab
        self.readAgain = readAgain
    }

    /// The list as it is now. A list that was read stays when it couldn't be
    /// read again.
    public func list(now: Date, in zone: DrawingZone) -> List {
        if let versions = loader.newestAnswer(Calls.artifactVersions, read)?.versions {
            let shown = shown?.version.version ?? versions.first?.version
            return .listed(
                versions.enumerated().map { place, version in
                    VersionRow(
                        version, isNewest: place == 0, isShown: version.version == shown,
                        now: now, in: zone)
                })
        }
        if case .failed = loader.state(Calls.artifactVersions, read) { return .couldNotRead }
        return .reading
    }

    /// What the button that puts the earlier version back says.
    public var use: AppWords {
        let answer = loader.newestAnswer(Calls.artifactVersions, read)
        return answer?.rowsStay == true ? VersionWords.useLayout : VersionWords.use
    }

    /// The owner pressed "Try again" in the menu.
    public func tryAgain() async {
        await loader.tryAgain(Calls.artifactVersions, read)
    }

    /// The owner pressed a row.
    public func show(_ row: VersionRow) {
        guard !row.isNewest else { return showNewest() }
        guard shown?.version.version != row.version.version else { return }
        shown?.goingBack?.leave()
        seeNewest()
        shown = Shown(
            version: row.version,
            tabs: ArtifactTabs(
                read.artifact, version: row.version.version, tab: tab(), loader: loader, acts: nil),
            goingBack: acts?.control(for: Calls.artifactGoBack))
    }

    /// The newest version is on the screen again.
    public func showNewest() {
        shown?.goingBack?.leave()
        shown = nil
    }

    /// The owner pressed "Use this version".
    public func useShown() async {
        guard let shown, let control = shown.goingBack else { return }
        await control.press(
            ArtifactGoBackParams(
                artifact: read.artifact, to: shown.version.version, version: newestSeen))
    }

    /// Going back came to this state, at once or after "Try again".
    public func came(to state: ActState) async {
        switch state {
        case .done, .ended(.forgotten):
            // Done, or the owner would rather see what was saved.
            isComingBack = true
            await readAgain()
            isComingBack = false
            showNewest()
        case .refused:
            // Something was changed since, and the refusal says so.
            await tryAgain()
            seeNewest()
        default: break
        }
    }

    private func seeNewest() {
        let versions = loader.newestAnswer(Calls.artifactVersions, read)?.versions
        newestSeen = versions?.first?.version ?? newestSeen
    }
}

/// One row of the menu.
public struct VersionRow: Sendable, Equatable, Identifiable {
    /// The version's number.
    public var id: Int { version.version }
    /// The version.
    public let version: ArtifactVersion
    /// Whether it is the artifact as it is now.
    public let isNewest: Bool
    /// Whether it is on the screen.
    public let isShown: Bool
    /// "Now", or when it was saved.
    public let title: AppWords
    /// What was done, in the app's words. `line` follows it.
    public let did: AppWords
    /// The words that were changed, when there are any to give.
    public let line: MarkedText?

    init(
        _ version: ArtifactVersion, isNewest: Bool, isShown: Bool, now: Date, in zone: DrawingZone
    ) {
        self.version = version
        self.isNewest = isNewest
        self.isShown = isShown
        title =
            isNewest
            ? VersionWords.now : nearMoment(version.at.date, now: now, in: zone)
        did = VersionWords.did(version, now: now, in: zone)
        line = version.work == .changed ? version.line : nil
    }
}

// The web sites page: each site the browser may read, whether a sign-in is
// kept for it, "Sign out" for one that is and "Sign in" for one that is
// not. A sign-in's host comes from `site.list` only: the contract has no
// call that adds a site, so the owner never types a host that reaches a
// command, and "Add a web site" is drawn off.

import Foundation
import LinkRecords
import Observation
import Words

/// What the web sites page shows.
public enum SitesState: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The sites, in the service's order.
    case rows([SiteRow])
}

/// One site's row.
public struct SiteRow: Sendable, Equatable, Identifiable {
    /// The site's host.
    public let host: String
    /// Whether a sign-in is kept for it, as its line says.
    public let line: AppWords
    /// Whether a sign-in is kept, which draws "Sign out" in place of
    /// "Sign in".
    public let signedIn: Bool

    /// The host names the row.
    public var id: String { host }
}

/// Builds the web sites page.
public func sitesState(_ read: ReadState<SiteListReturns>, zone: DrawingZone) -> SitesState {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer): return .rows(answer.sites.map { siteRow($0, zone: zone) })
    }
}

private func siteRow(_ site: Site, zone: DrawingZone) -> SiteRow {
    guard site.signedIn else {
        return SiteRow(host: site.host, line: "No sign-in", signedIn: false)
    }
    let ends: AppWords =
        site.signInEnds.map { " It ends on \(MemoryDays.day($0.date, in: zone))." } ?? ""
    return SiteRow(
        host: site.host,
        line:
            "Signed in.\(ends) It asks before each page it opens and each field it types into.",
        signedIn: true)
}

/// The web sites page's presses.
@MainActor @Observable public final class SitesActs {
    /// "Sign out" of each site, made at its first press.
    public private(set) var signOuts: [String: ActControl<SiteSignOutParams, SiteSignOutReturns>] =
        [:]
    /// The sign-in of each site, made at its first press.
    public private(set) var signIns:
        [String: SignInStep<SiteTookSignInParams, SiteTookSignInReturns>] = [:]
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let steps: StepRunner?
    @ObservationIgnored private let source: StepSource

    /// The presses, through the act runner and the steps of the source that
    /// drew the page. The reader has neither.
    public init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        self.acts = acts
        self.steps = steps
        self.source = source
    }

    /// The owner pressed "Sign out" on a site's row.
    public func signOut(_ host: String) async {
        guard let control = signOutControl(host) else { return }
        await control.press(SiteSignOutParams(host: host))
    }

    /// "Sign out" of one site, or nil on a source with no act runner.
    public func signOutControl(_ host: String) -> ActControl<
        SiteSignOutParams, SiteSignOutReturns
    >? {
        if let made = signOuts[host] { return made }
        guard let acts else { return nil }
        let control = acts.control(for: Calls.siteSignOut)
        signOuts[host] = control
        return control
    }

    /// The owner pressed "Sign in" on a site's row. The host reaches the
    /// command only when it is one `site.list` gave: `listed` is that
    /// list, never words the owner typed.
    public func signIn(_ host: String, listed: [String]) async {
        await signInStep(host).signIn(
            .siteSignIn, .host(host, from: listed), tell: SiteTookSignInParams(host: host))
    }

    /// The sign-in of one site.
    public func signInStep(_ host: String) -> SignInStep<
        SiteTookSignInParams, SiteTookSignInReturns
    > {
        if let made = signIns[host] { return made }
        let step = SignInStep(steps: steps, source: source, acts: acts, tell: Calls.siteTookSignIn)
        signIns[host] = step
        return step
    }

    /// The page closed: each act's answer is let go.
    public func closed() {
        for control in signOuts.values { control.leave() }
        for step in signIns.values { step.telling?.act.leave() }
    }
}

/// The hosts `site.list` gave, the only hosts a sign-in may name.
public func listedHosts(_ read: ReadState<SiteListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.sites.map(\.host)
}

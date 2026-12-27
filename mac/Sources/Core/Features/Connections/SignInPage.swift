// The first of the two steps of connecting an account: what the owner does
// to sign in, in the service's order, with a control on each part. The
// service says what is done and what it needs. The page lays that out: a
// part with a web page opens it, the part before the last takes what the
// owner copies over, and the last one signs in.

import Foundation
import LinkRecords
import Words

/// What signs in to an account, one that is there or a new one.
public struct SignInPage: Sendable, Equatable {
    /// The app.
    public let app: AppHead
    /// Why an account that was connected must be signed in to again, or nil
    /// for one being connected for the first time.
    public let ended: AppWords?
    /// Who asks for the password, for a sign-in in the browser.
    public let lead: AppWords?
    /// That a key is made first, for a sign-in that asks for one.
    public let first: AppWords?
    /// What the owner does, in order.
    public let parts: [SignInPart]
    /// Under the parts: where a secret typed there is kept.
    public let foot: AppWords?
    /// What the owner types, which says how a sign-in is waited for.
    public let typed: SignInTyped
    /// Why the browser may show an error and no way on, and what to press
    /// then. Google shows one to anyone but the key's own account, and sends
    /// no answer back. Nil where that can't happen.
    public let blocked: AppWords?
    /// What still works once the account is disconnected, when something does.
    public let kept: AppWords?

    /// The same page for an account that works, where nothing has ended.
    var renewing: SignInPage {
        SignInPage(
            app: app, ended: nil, lead: lead, first: first, parts: parts, foot: foot, typed: typed,
            blocked: blocked, kept: kept)
    }
}

/// One part of signing in.
public struct SignInPart: Sendable, Equatable, Identifiable {
    /// Its place, from 1.
    public let number: Int
    /// What it is.
    public let title: RecordText
    /// How it is done, when its title does not say it all.
    public let say: RecordText?
    /// What the owner presses or fills in.
    public let control: SignInControl

    /// The place names the part.
    public var id: Int { number }
}

/// What a part of signing in has under its words.
public enum SignInControl: Sendable, Equatable {
    /// Nothing: the words are all there is.
    case none
    /// A button that opens this web page.
    case open(page: String, words: AppWords)
    /// The fields for what the owner copies over.
    case type(SignInTyped)
    /// The button that signs in.
    case signIn(AppWords)
}

/// What the owner copies over for a sign-in.
public enum SignInTyped: Sendable, Equatable {
    case nothing, clientId, clientIdAndSecret, token
}

/// Builds the sign-in page of an account that is there. Its key is kept with
/// its sign-in, so one that still has a sign-in needs no new key. `offered` is
/// nil for a server of the owner's own.
func signInPage(_ connector: Connector, offered: OfferedConnector?, zone: DrawingZone)
    -> SignInPage
{
    let app = AppHead(service: connector.service, title: connector.title)
    let ended = ended(connector, zone: zone)
    guard let offered else { return signInPage(app, ended: ended, needs: .nothing, steps: []) }
    // A token is typed anew each time, as nothing of the last one can be used.
    guard connector.signedInSince != nil, offered.needs != .token else {
        return signInPage(app, ended: ended, needs: offered.needs, steps: offered.steps)
    }
    return signInPage(app, ended: ended, needs: .nothing, steps: offered.again)
}

/// The sign-in page of an app for what must be typed, with the owner's steps.
func signInPage(
    _ app: AppHead, ended: AppWords?, needs: SignInNeeds, steps: [SetUpStep],
    onBlocked: AppWords = AccountWords.useTheKeysAccount
) -> SignInPage {
    let typed = typedFor(needs)
    let entry = accountEntry(app.service)
    let company = entry?.company
    return SignInPage(
        app: app, ended: ended, lead: typed == .token ? nil : AccountWords.browserOpens(company),
        first: typed == .clientIdAndSecret ? company.map(AccountWords.firstTime) : nil,
        parts: signInParts(company, steps: steps, typed: typed),
        foot: holdsSecret(typed) ? AccountWords.keptInKeychain : nil, typed: typed,
        blocked: entry?.typedClient == .idAndSecret ? onBlocked : nil, kept: entry?.kept)
}

private func typedFor(_ needs: SignInNeeds) -> SignInTyped {
    switch needs {
    case .clientId: .clientId
    case .clientIdAndSecret: .clientIdAndSecret
    case .token: .token
    default: .nothing
    }
}

private func holdsSecret(_ typed: SignInTyped) -> Bool {
    typed == .clientIdAndSecret || typed == .token
}

private func signInParts(_ company: AppWords?, steps: [SetUpStep], typed: SignInTyped)
    -> [SignInPart]
{
    let button = typed == .token ? AccountWords.connect : AccountWords.signIn(company)
    guard !steps.isEmpty else {
        return [
            SignInPart(
                number: 1, title: RecordText(AccountWords.signInTitle.text),
                say: nil, control: .signIn(button))
        ]
    }
    return steps.enumerated().map { place, step in
        let control: SignInControl
        if place == steps.count - 1 {
            control = .signIn(button)
        } else if place == steps.count - 2, typed != .nothing {
            control = .type(typed)
        } else if let page = step.page {
            control = .open(page: page, words: AccountWords.openPage(company))
        } else {
            control = .none
        }
        return SignInPart(
            number: place + 1, title: RecordText(step.title), say: step.say.map { RecordText($0) },
            control: control)
    }
}

/// An account whose tools were approved was connected before, so its page
/// says why it is back at the sign-in.
private func ended(_ connector: Connector, zone: DrawingZone) -> AppWords? {
    guard connector.approvedAt != nil else { return nil }
    guard let ends = connector.signInEnds else { return AccountWords.signedOut }
    return "Your sign-in expired on \(dayAndWholeMonth(ends.date, in: zone))"
}

// What the owner types.

/// What the owner typed, as the sign-in's command reads it: a line for each
/// value. An id, a secret or a token holds no space, so one copied over
/// with a line's end or a space loses it. Otherwise the rest of a value
/// would be read as the next one.
@MainActor public func typedLines(_ values: [[UInt8]]) -> SecretHolder {
    var lines: [UInt8] = []
    for value in values {
        lines += value.filter { $0 > UInt8(ascii: " ") }
        lines.append(UInt8(ascii: "\n"))
    }
    return SecretHolder(lines)
}

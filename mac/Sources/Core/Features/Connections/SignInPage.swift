// The first of the two steps of connecting an account: what the owner does
// to sign in, in the service's order, with a control on each part. The
// service says what is done and what it needs. The page lays that out: a
// part with a web page opens it, the part before the last takes what the
// owner copies over, and the last one signs in.

import Foundation
import LinkRecords
import Words

/// An account as every page about it names it.
public struct AccountHead: Sendable, Equatable {
    /// The connector's server, which every act about it names.
    public let server: String
    /// What the owner calls it.
    public let title: RecordText
    /// What a chat can do with it, when the service says.
    public let about: RecordText?
    /// The icon it is drawn with.
    public let icon: AccountIcon

    init(_ server: String, _ offered: OfferedConnector?) {
        self.server = server
        title = RecordText(offered?.title ?? server)
        about = offered.map { RecordText($0.about) }
        icon = accountEntry(server)?.icon ?? .other
    }
}

/// The page that signs in to an account.
public struct SignInPage: Sendable, Equatable {
    /// The account.
    public let head: AccountHead
    /// Whether the account's connector is there already.
    public let added: Bool
    /// Why an account that was connected must be signed in to again, or nil
    /// for one being connected for the first time.
    public let ended: SignInEnded?
    /// What the owner does, in order.
    public let parts: [SignInPart]
    /// Under the parts: where what is given is kept.
    public let foot: AppWords
    /// What the owner types, which says how a sign-in is waited for.
    public let typed: SignInTyped

    /// The same page for an account that works, where nothing has ended.
    var renewing: SignInPage {
        SignInPage(head: head, added: added, ended: nil, parts: parts, foot: foot, typed: typed)
    }
}

/// Why an account needs a new sign-in.
public struct SignInEnded: Sendable, Equatable {
    /// What happened.
    public let title: AppWords
    /// What still holds.
    public let line: AppWords
}

/// One part of signing in.
public struct SignInPart: Sendable, Equatable, Identifiable {
    /// Its place, from 1.
    public let number: Int
    /// What it is.
    public let title: RecordText
    /// How it is done.
    public let say: RecordText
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

/// Builds the sign-in page of an account from what the list says of it.
/// `connector` is nil while the account is only on offer, and `offered` for
/// a connector of the owner's own.
func signInPage(
    _ server: String, connector: Connector?, offered: OfferedConnector?, zone: DrawingZone
) -> SignInPage {
    let typed = typedFor(offered?.needs)
    return SignInPage(
        head: AccountHead(server, offered), added: connector != nil,
        ended: connector.flatMap { ended($0, zone: zone) },
        parts: signInParts(server, offered: offered, typed: typed),
        foot: typed == .token ? AccountWords.tokenKeptInKeychain : AccountWords.keptInKeychain,
        typed: typed)
}

private func typedFor(_ needs: SignInNeeds?) -> SignInTyped {
    switch needs {
    case .clientId: .clientId
    case .clientIdAndSecret: .clientIdAndSecret
    case .token: .token
    default: .nothing
    }
}

private func signInParts(_ server: String, offered: OfferedConnector?, typed: SignInTyped)
    -> [SignInPart]
{
    let company = accountEntry(server)?.company
    let button = typed == .token ? AccountWords.connect : AccountWords.signIn(company)
    guard let steps = offered?.steps, !steps.isEmpty else {
        return [
            SignInPart(
                number: 1, title: RecordText(AccountWords.signInStep.text),
                say: RecordText("Allow access in your browser."),
                control: .signIn(button))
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
            number: place + 1, title: RecordText(step.title), say: RecordText(step.say),
            control: control)
    }
}

/// An account whose tools were approved was connected before, so its page
/// says why it is back at the sign-in.
private func ended(_ connector: Connector, zone: DrawingZone) -> SignInEnded? {
    guard connector.approvedAt != nil else { return nil }
    guard let ends = connector.signInEnds else {
        return SignInEnded(title: AccountWords.signedOut, line: AccountWords.choicesKept)
    }
    return SignInEnded(
        title: "Your sign-in expired on \(MemoryDays.day(ends.date, in: zone))",
        line: AccountWords.choicesKept)
}

// What the owner types.

/// The days a new token lasts, as the page it is made on is filled in.
private let tokenDays = 90

/// The day a token made now ends, for the field to start at.
public func tokenEnd(from now: Date, in zone: DrawingZone) -> Date {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar.date(byAdding: .day, value: tokenDays, to: now) ?? now
}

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

/// A token's last day, as the sign-in's command reads it: 2027-03-22.
public func tokenEndLine(_ day: Date, in zone: DrawingZone) -> [UInt8] {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let parts = calendar.dateComponents([.year, .month, .day], from: day)
    let year = AppWords(parts.year ?? 0, digits: 4)
    let month = AppWords(parts.month ?? 0, digits: 2)
    let dayOfMonth = AppWords(parts.day ?? 0, digits: 2)
    return Array("\(year)-\(month)-\(dayOfMonth)".utf8)
}

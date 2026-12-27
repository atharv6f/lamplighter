// What waits until the owner has signed in to an account again: a chat's run,
// or a job that was due.

import LinkRecords
import Words

/// An account whose new sign-in a run waits for.
public struct SignInAwaited: Sendable, Equatable {
    /// The account's server, whose page has the sign-in.
    public let server: String
    /// Its name in plain words.
    var name: JobsLine {
        JobsLine([.record(RecordText(ToolNames.readable(serviceOfAccount(server))))])
    }
    /// What the chat says while its run waits.
    public var line: JobsLine { JobsLine(ChatWords.waitsForSignIn) + name + ChatWords.again }
}

/// The account a due time waits for, or nil when it waits for none. The
/// service gives it after the reason, "sign_in_needed:google-calendar".
func signInAwaited(_ occurrence: Occurrence) -> SignInAwaited? {
    let start = "sign_in_needed:"
    guard occurrence.state == .waiting, let reason = occurrence.reason,
        reason.hasPrefix(start)
    else { return nil }
    return SignInAwaited(server: String(reason.dropFirst(start.count)))
}

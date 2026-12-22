// The status area's own words: the words of its values and of its states
// that the shared wording does not have.

import LinkRecords
import Words

/// The status area's words.
public enum StatusWords {
    /// The label over the programs the service needs.
    public static let needs: AppWords = "What it needs to work"
    /// The label over the latest notices.
    public static let latestNotices: AppWords = "Latest notices"
    /// The row that says where the service writes its log, which a fault's
    /// line sends the owner to.
    public static let log: AppWords = "Lamplighter's log"
    /// The link to every notice.
    public static let allNotices: AppWords = "All notices"
    /// The notices page's title.
    public static let notices: AppWords = "Notices"
    /// What the notices page says it holds.
    public static let noticesLead: AppWords =
        "What Lamplighter told you itself, outside any chat. Each one is saved before it is shown, so none is lost."
    /// The status page's name, on the link back to it.
    public static let status: AppWords = "Status"
    /// Under a notice a copy of which went to the phone.
    public static let alsoToPhone: AppWords = "Also sent to your phone"
    /// In place of the notices while the service has told nothing yet.
    public static let noNoticesYet: AppWords = "Nothing yet."
    /// The heartbeat's row.
    public static let heartbeat: AppWords = "Heartbeat"
    /// After the model's name, when only the model on this Mac does the work.
    public static let allWorkRunsOnIt: AppWords = ". All work runs on it."
    /// The press at the page's foot that restarts the service.
    public static let restart: AppWords = "Restart"
    /// The press at the page's foot that stops the service.
    public static let stop: AppWords = "Stop"
    /// Before what the step said, when "Restart" did not do its work.
    public static let didNotRestart: AppWords = "Lamplighter did not restart."
    /// Before what the step said, when "Stop" did not do its work.
    public static let didNotStop: AppWords = "Lamplighter did not stop."

    /// A program that answers.
    static let answering: AppWords = "Answering"
    /// The heartbeat's line, set up or not, and its state when it is not.
    static let heartbeatOn: AppWords =
        "If this Mac goes silent, the outside service you chose notices."
    static let heartbeatOff: AppWords =
        "Not set up. It is a choice: an outside service that notices if this Mac goes silent."
    static let heartbeatOffState: AppWords = "Off"
    static let noPingYet: AppWords = "No ping yet"
    /// Under the day's runs, when only the model on this Mac does the work.
    static let noMoneySpent: AppWords =
        "No money is spent. The model on this Mac has no price."

    /// The page's heading, by the service's state. A state this app does not
    /// know is said as the shell's band says it.
    static func heading(_ state: ServiceState) -> AppWords {
        switch state {
        case .serving: "Lamplighter is running"
        case .reading: "Lamplighter is checking open runs"
        case .safeMode: "Lamplighter is in safe mode"
        default: "Lamplighter is in a state this app does not know"
        }
    }

    /// The programs the service watches, by the names it gives them, as the
    /// canvas names each, with the line under the name where it has one.
    /// The local model's line is its name, which the row adds itself.
    static let programs: [String: (name: AppWords, detail: AppWords?)] = [
        "Local model": ("The model on this Mac", nil),
        "Screen": ("The instruction detector", "Reads outside text before any model sees it"),
        "Phoenix": ("Phoenix, the trace viewer", nil),
    ]

    /// The words of a program that has stopped answering.
    static func notAnswering(since: AppWords) -> AppWords {
        "Not answering since " + since
    }

    /// The press a notice that needs the owner offers, by its kind: the
    /// place the notice is about. The canvas draws two; a kind with no
    /// place of its own offers none.
    static let noticeOpens: [NoticeKind: NoticeOpens] = [
        .connector: NoticeOpens(words: "Review", route: .connections),
        .improvement: NoticeOpens(words: "Look", route: .improvement),
    ]
}

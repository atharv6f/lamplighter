// The words of what was sent and changed.

import Foundation
import LinkRecords
import Words

/// The words of "Sent and changed" and of the page of one thing in it.
public enum SentWords {
    /// The page's title, and the row that opens it.
    public static let title: AppWords = "Sent and changed"
    /// With nothing in the list.
    public static let nothing: AppWords = "Nothing has left this Mac yet"
    /// The list or one thing could not be read.
    public static let couldNotRead: AppWords = "This could not be read"
    /// The control that puts one back.
    public static let undo: AppWords = "Undo"
    /// It was put back.
    public static let undone: AppWords = "Undone"
    /// The undo was read and there is no plain way back any more.
    public static let changedSince: AppWords = "It can't be undone now"
    /// Over the moments of one thing.
    public static let howItWent: AppWords = "How it went"
    /// The first moment of something that asked.
    static let asked: AppWords = "Lamplighter asked you."
    /// The control that opens the chat it was made in.
    public static let openChat: AppWords = "Open the chat"
    /// The control that opens the job it was made for.
    public static let openJob: AppWords = "Open the job"
    /// Opens what Lamplighter had asked to send, before the owner changed it.
    public static let askedFirst: AppWords = "Before you changed it"

    /// Why each was let out: it picks words with the job's name or none.
    public static let yesGiven = WordTable<YesGiven>([
        .notAsked: "You asked for it", .press: "You said yes",
        .touch: "You said yes with Touch ID",
    ])

    /// What a thing that went out is called, with whom or what it was for.
    static func title(_ change: SentChange) -> [MemoryPiece] {
        let to = change.to.map { MemoryPiece.record(RecordText($0.text)) }
        let about = change.about.map { MemoryPiece.record(RecordText($0.text)) }
        switch (change.label, to, about) {
        case ("sent_email", let to?, _): return [.words("Emailed "), to]
        case ("added_event", _, let about?):
            return [.words("Put “"), about, .words("” in your calendar")]
        case ("saved_email_draft", _, let about?): return [.words("Saved a draft: "), about]
        case ("saved_drive_copy", _, let about?):
            return [.words("Put “"), about, .words("” in Google Drive")]
        case ("added_notion_page", _, let about?): return [.words("Added a Notion page: "), about]
        case ("used_tool", _, _): return [toolName(change.tool)]
        default:
            switch StepWords.done(label: change.label, tool: change.tool) {
            case .words(let words): return [.words(words)]
            case .tool: return [toolName(change.tool)]
            }
        }
    }

    private static func toolName(_ tool: String) -> MemoryPiece {
        switch ToolNames.name(tool) {
        case .words(let words): .words(words)
        case .named(let name): .record(name)
        }
    }

    /// Who said yes to it: "On its own, for Job search", "You said yes".
    static func who(_ change: SentChange) -> [MemoryPiece] {
        if change.yes == .notAsked, let job = change.job {
            return [.words("On its own, for "), .record(jobsName(job.job))]
        }
        guard case .words(let words) = yesGiven.shown(change.yes) else { return [] }
        return [.words(words)]
    }

    /// What the owner should know of it beside its row.
    static func note(_ change: SentChange, zone: DrawingZone) -> AppWords? {
        if let at = change.undoneAt { return undone + ", " + clockTime(at.date, in: zone) }
        return isUnsure(change.state) ? unsure(change) : nil
    }

    private static func isUnsure(_ state: EffectState) -> Bool {
        state != .done && state != .resolved && state != .undone
    }

    /// It is not known whether it happened, and where to look.
    private static func unsure(_ change: SentChange) -> AppWords {
        switch change.label {
        case "sent_email": "It may not have gone out. Look in Sent in Gmail."
        case "saved_email_draft": "It may not have been saved. Look in Drafts in Gmail."
        case "added_event": "It may not have been added. Look in your calendar."
        case "saved_drive_copy": "It may not have been made. Look in your Google Drive."
        default: "It may not have happened. Look there to be sure."
        }
    }

    /// The moment of the yes.
    static func saidYes(_ yes: YesGiven, changed: Bool) -> AppWords {
        let how: AppWords = yes == .touch ? "with Touch ID" : ""
        let what: AppWords = changed ? "You changed it and said yes" : "You said yes"
        return how.text.isEmpty ? what + "." : what + " " + how + "."
    }

    /// The moment it went out, or was done where nothing reached anyone.
    static func outcome(_ change: SentChange) -> AppWords {
        switch change.label {
        case "sent_email", "sent_slack_message":
            isUnsure(change.state) ? "It is not known whether it went." : "It went out."
        default:
            isUnsure(change.state) ? "It is not known whether it was done." : "It was done."
        }
    }

    /// Why it can't be put back.
    static func noWayBack(_ change: SentChange) -> AppWords {
        switch change.label {
        case "sent_email": "An email can't be taken back."
        case "sent_slack_message": "A message can't be taken back from here."
        default: "This can't be undone from here."
        }
    }

    /// The day over a group: "Today", "Yesterday", "Sunday", "December 3".
    static func day(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
        switch daysFromToday(moment, now: now, in: zone) {
        // A moment after now comes from a clock a little ahead.
        case 0...: "Today"
        case -1: "Yesterday"
        case -6 ... -2: longWeekday(moment, in: zone)
        default: dayAndWholeMonth(moment, in: zone)
        }
    }
}

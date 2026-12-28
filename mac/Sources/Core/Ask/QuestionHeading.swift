// What a question's card and its ended line say it asks: the app's own
// question for the call's label, "Save this file?", then what the call would
// touch, "app-test-note.txt", as the design's past questions draw it. The
// words are the app's, picked by the fixed label the service built from the
// saved call; the target is the model's text, drawn as it is with its unseen
// characters marked. A press on a page is named by the part it presses,
// "Submit order", which the service checked against the page before it
// asked; its target would name only the page, which the box shows. A job to
// run and a new skill are named by the argument that holds the name, since
// their target says "job:" or "skill:" before it. A job is
// named inside its question, "Set up the job evening-notes?" or "Change the
// job evening-notes?". A label this app has no question for keeps the title
// the harness wrote.

import LinkRecords
import Words

/// A question's heading.
public enum QuestionHeading: Sendable, Equatable {
    /// The app's question for the label, then what the call would touch, if
    /// it names anything.
    case asks(AppWords, target: MarkedText?)
    /// The app's question for a job, with the job's name in it.
    case setsUp(JobsLine)
    /// The harness's title, for a label this app has no question for.
    case harness(MarkedText)
}

extension Question {
    /// The heading: the app's question for the label, else the harness's
    /// title. The line the Mac's prompt shows never uses it, since its target
    /// is the model's text. A question for several changes says how many, and
    /// the card lists them.
    public var heading: QuestionHeading {
        if let also, !also.isEmpty {
            return .asks(QuestionWords.asks(changes: also.count + 1), target: nil)
        }
        return ownHeading ?? .harness(title)
    }

    /// The heading of the call the question's own fields name. Nil for a label
    /// this app has no question for.
    private var ownHeading: QuestionHeading? {
        // The service wrote the line from the change it would make, so it says
        // more than the call's own words.
        if let ownChange {
            return .asks(QuestionWords.makeThisChange, target: ownChange.line)
        }
        if let draft = proposesJob {
            guard draft.before == nil else { return .setsUp(jobsChangeHeading(draft)) }
            // As the form's review asks it, since both set up a job.
            let name = JobsLine([.record(RecordText(draft.job.id.rawValue))])
            return .setsUp(JobsLine("Set up the job ") + name + "?")
        }
        return calledFor(label: label, target: target, arguments: arguments)
    }

    /// The changes the question asks for, the one its own fields name first.
    public var changes: [AskedChange] {
        // The heading says a change to Lamplighter's own pages in full, unless
        // it was too long to: then the call's words are there to read.
        let isSaidInFull = ownChange.map { !$0.line.cut } ?? false
        let first = AskedChange(
            step: step, tool: tool, heading: ownHeading ?? namedBy(target, tool: tool),
            account: account, isSeenByOthers: seenByOthers == true && actionClass != .read,
            goesTo: goesTo, label: label, was: ownChange?.was,
            arguments: isSaidInFull ? [] : arguments)
        return [first]
            + (also ?? []).map { more in
                let heading = calledFor(
                    label: more.label, target: more.target, arguments: more.arguments)
                return AskedChange(
                    step: more.step, tool: more.tool,
                    heading: heading ?? namedBy(more.target, tool: more.tool),
                    account: more.account,
                    isSeenByOthers: more.seenByOthers == true && more.actionClass != .read,
                    goesTo: more.goesTo, label: more.label, arguments: more.arguments)
            }
    }
}

/// The app's question for a call of this label and what the call would touch.
/// Nil for a label this app has no question for.
private func calledFor(label: String?, target: MarkedText?, arguments: [Argument])
    -> QuestionHeading?
{
    guard let label, let asks = QuestionWords.asks(label: label) else { return nil }
    guard let naming = questionsNamingArgument[label] else { return .asks(asks, target: target) }
    return .asks(asks, target: arguments.first { $0.name == naming }?.value)
}

/// What stands for one change of several that this app has no question for:
/// what it would touch, or its tool. The harness's title is about them all.
private func namedBy(_ target: MarkedText?, tool: String) -> QuestionHeading {
    .harness(target ?? MarkedText(text: tool, source: .harness, unseen: [], cut: false))
}

/// The argument that names what the call is about, for a label whose target
/// does not say it as a person would.
private let questionsNamingArgument = [
    questionsPressLabel: "element", "ran_job": "job", "proposed_skill": "name",
    changedSkillLabel: "skill", "sent_email": "subject", "saved_email_draft": "subject",
    "added_event": "summary",
]

/// The label of a change to a line of a skill.
let changedSkillLabel = "changed_skill"

/// The label of an ask for one folder of the Mac.
let folderAskedLabel = "asked_for_folder"

/// The label of a press on a page.
let questionsPressLabel = "pressed_on_page"

extension QuestionWords {
    /// The question for a change to one of Lamplighter's own pages, before what
    /// is so after it.
    static let makeThisChange: AppWords = "Make this change?"

    /// The question for several changes, which the card then lists.
    static func asks(changes count: Int) -> AppWords {
        "Make these \(count) changes?"
    }

    /// The question for a call of this label, the target left to follow it:
    /// "Read this web page?". Nil for a label this app has no question for,
    /// and for no label: a service older than the label sends none.
    static func asks(label: String?) -> AppWords? {
        guard let label else { return nil }
        return switch label {
        case "wrote_file": "Save this file?"
        case "edited_file": "Change this file?"
        case "read_file": "Read this file?"
        case "searched_files": "Search these files?"
        case "read_web_page": "Read this web page?"
        case "searched_web": "Search the web for this?"
        case "researched_web": "Research this on the web?"
        case "ran_command": "Run this command?"
        case "ran_job": "Run this job now?"
        case "proposed_skill": "Keep this new skill?"
        case changedSkillLabel: "Change this skill from now on?"
        case questionsPressLabel: "Press this on the page?"
        case "sent_email": "Send this email?"
        case "saved_email_draft": "Save this draft?"
        case "changed_lamplighter": "Change this in Lamplighter?"
        case "added_event": "Add this event?"
        case folderAskedLabel: "Open this folder to Lamplighter?"
        default: nil
        }
    }
}

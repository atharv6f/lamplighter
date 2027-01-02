// What a question's card and its ended line say it asks: the app's own
// question for the call's label, "Save file?", then what the call would touch,
// "app-test-note.txt". The words are the app's, picked by the fixed label the
// service built from the saved call; the target is the model's text, drawn as
// it is with its unseen characters marked. The card leaves the target out where
// its body shows it, so its title is only the question. A press on a page is
// named by the part it presses, "Submit order", which the service checked
// against the page before it asked; its target would name only the page. A job
// to run and a new skill are named by the argument that holds the name, since
// their target says "job:" or "skill:" before it. A job or a skill that is
// changed is named inside its question, "Update humanize-writing?". A label this
// app has no question for is asked as an action, and the card names its tool.

import LinkRecords
import Words

/// A question's heading.
public enum QuestionHeading: Sendable, Equatable {
    /// The app's question for the label, then what the call would touch, if
    /// it names anything.
    case asks(AppWords, target: MarkedText?)
    /// The app's question for a job, with the job's name in it.
    case setsUp(JobsLine)
    /// What one change of several would touch, or its tool, for a label this app has
    /// no question for.
    case harness(MarkedText)
}

extension Question {
    /// The heading: the app's question for the label, else the same question for
    /// every tool with the tool's name after it. The line the Mac's prompt shows never
    /// uses it, since its target is the model's text. A question for several changes
    /// says how many, and the card lists them.
    public var heading: QuestionHeading {
        isAboutSeveral
            ? asksForAll(count: changes.count)
            : ownHeading ?? .asks(anyAction, target: named(tool: tool))
    }

    /// The title of the question's card, whose body shows what the call would
    /// touch. `count` is how many of the changes the owner would say yes to.
    func cardHeading(count: Int) -> QuestionHeading {
        if isAboutSeveral || deletes == true { return asksForAll(count: count) }
        // The body of a new skill has all but its name, and the body of a change to one
        // of Lamplighter's own pages only what is so before it.
        if label == newSkillLabel || ownChange != nil { return heading }
        // The body names the tool.
        if ownHeading == nil { return .asks(anyAction, target: nil) }
        guard case .asks(let words, _) = heading, !arguments.isEmpty else { return heading }
        return .asks(words, target: nil)
    }

    private func asksForAll(count: Int) -> QuestionHeading {
        let words: AppWords =
            if deletes == true {
                "Delete permanently?"
            } else if isEveryEmail {
                count == 1 ? "Send 1 email?" : "Send \(count) emails?"
            } else {
                count == 1 ? "Allow 1 action?" : "Allow \(count) actions?"
            }
        return .asks(words, target: nil)
    }

    /// Whether it is put for more than one change.
    var isAboutSeveral: Bool { also?.isEmpty == false }

    /// Whether each change it is put for sends an email.
    var isEveryEmail: Bool {
        label == sentEmailLabel && (also ?? []).allSatisfy { $0.label == sentEmailLabel }
    }

    /// The heading of the call the question's own fields name. Nil for a label
    /// this app has no question for.
    var ownHeading: QuestionHeading? {
        // The service wrote the line from the change it would make, so it says
        // more than the call's own words.
        if let ownChange {
            return .asks(QuestionWords.makeThisChange, target: ownChange.line)
        }
        if let draft = proposesJob, draft.watch != nil {
            guard draft.before == nil else { return .setsUp(checkChangeHeading(draft)) }
            // Its name comes with the row after the yes, and is mostly the chat's own.
            return .setsUp(JobsLine(CheckWords.startThis))
        }
        if let draft = proposesJob {
            guard draft.before == nil else { return .setsUp(jobsChangeHeading(draft)) }
            let name = JobsLine([.record(jobsName(draft.job))])
            return .setsUp(JobsLine("Create the job ") + name + "?")
        }
        if label == pushedLabel, let target, let repository = repositoryPushed(target) {
            return .setsUp(
                JobsLine("Push changes to ") + JobsLine([.record(RecordText(repository))]) + "?")
        }
        // A name with characters that can't be seen stands in the box, which marks them.
        let does: AppWords? =
            switch label {
            case newSkillLabel: "Create the skill "
            case changedSkillLabel: "Update "
            default: nil
            }
        if let label, let does, let naming = questionsNamingArgument[label],
            let skill = arguments.first(where: { $0.name == naming })?.value,
            skill.unseen.isEmpty, !skill.cut
        {
            return .setsUp(JobsLine(does) + JobsLine([.record(RecordText(skill.text))]) + "?")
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
            isSentForGood: outward && !canUndo && actionClass != .read,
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
                    isSentForGood: more.outward && !more.canUndo && more.actionClass != .read,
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
    if unnamedLabels.contains(label) { return .asks(asks, target: nil) }
    guard let naming = questionsNamingArgument[label] else { return .asks(asks, target: target) }
    return .asks(asks, target: arguments.first { $0.name == naming }?.value)
}

/// What stands for one change of several that this app has no question for:
/// what it would touch, or its tool. The harness's title is about them all.
private func namedBy(_ target: MarkedText?, tool: String) -> QuestionHeading {
    .harness(target.map { nameOfTarget($0, of: tool) } ?? named(tool: tool))
}

/// The tool's name as an owner page writes it. The service names the tool, never the
/// model.
private func named(tool: String) -> MarkedText {
    let name = ToolNames.ownWords(tool)?.text ?? ToolNames.readable(tool)
    return MarkedText(text: name, source: .harness, unseen: [], cut: false)
}

/// The question for a label this app has none of its own for.
private let anyAction: AppWords = "Allow this action?"

/// The labels whose target is a code or a whole address, which tells a person nothing.
private let unnamedLabels: Set<String> = [
    pushedLabel, "sent_slack_message", "saved_slack_draft", "added_notion_page",
]

/// The argument that names what the call is about, for a label whose target
/// does not say it as a person would.
private let questionsNamingArgument = [
    questionsPressLabel: "element", "ran_job": "job", newSkillLabel: "name",
    changedSkillLabel: "skill", sentEmailLabel: "subject", "saved_email_draft": "subject",
    "added_event": "summary", "saved_drive_copy": "title",
]

/// The label of a new skill to make.
let newSkillLabel = "proposed_skill"

/// The label of a change to a skill.
let changedSkillLabel = "changed_skill"

/// The label of a push to a repository.
private let pushedLabel = "pushed_branch"

/// The repository's name in a push's target, which is its address and the branch.
/// Nil for a target of another form, or one with a character that can't be seen.
private func repositoryPushed(_ target: MarkedText) -> String? {
    let parts = target.text.split(separator: " ")
    guard parts.count == 2, target.unseen.isEmpty, !target.cut,
        let last = parts[0].split(whereSeparator: { $0 == "/" || $0 == ":" }).last
    else { return nil }
    let name = last.hasSuffix(".git") ? last.dropLast(4) : last
    return name.isEmpty ? nil : String(name)
}

/// The label of an email to send.
let sentEmailLabel = "sent_email"

/// The label of an ask for one folder of the Mac.
let folderAskedLabel = "asked_for_folder"

/// The label of a press on a page.
let questionsPressLabel = "pressed_on_page"

extension QuestionWords {
    /// The question for a change to one of Lamplighter's own pages, before what
    /// is so after it.
    static let makeThisChange: AppWords = "Make this change?"

    /// The question for a call of this label, the target left to follow it:
    /// "Open web page?". Nil for a label this app has no question for,
    /// and for no label: a service older than the label sends none.
    static func asks(label: String?) -> AppWords? {
        guard let label else { return nil }
        return switch label {
        case "wrote_file": "Save file?"
        case "edited_file": "Edit file?"
        case "read_file": "Read file?"
        case "searched_files": "Search files?"
        case "read_web_page": "Open web page?"
        case "searched_web": "Search the web?"
        case "researched_web": "Research on the web?"
        case "ran_command": "Run command?"
        case "ran_job": "Run job?"
        case newSkillLabel: "Create skill?"
        case changedSkillLabel: "Update skill?"
        case questionsPressLabel: "Press on page?"
        case sentEmailLabel: "Send email?"
        case "saved_email_draft": "Save draft?"
        case "changed_lamplighter": "Change this in Lamplighter?"
        case "added_event": "Add event?"
        case folderAskedLabel: "Allow access to folder?"
        case pushedLabel: "Push changes?"
        case "sent_slack_message": "Post message?"
        case "saved_slack_draft": "Save draft?"
        case "added_notion_page": "Create page?"
        case "saved_drive_copy": "Save to Google Drive?"
        case "opened_account": "Open page as you?"
        default: nil
        }
    }
}

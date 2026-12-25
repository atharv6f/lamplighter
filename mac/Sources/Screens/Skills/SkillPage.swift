// The page of one skill: its name, its one line, where it was used last, who
// wrote it, which jobs work by it, its text as the version in use holds it
// (formatted, when Lamplighter wrote it), and the box whose message starts a
// chat with the skill named. "Edit" turns the page into the skill's form;
// once saved, the page says so, marks what changed and offers the earlier
// text back. Which of these the page shows is the view's own, so a picture
// takes it from its fixture's `skills.editing`, `skills.removing`,
// `skills.saved_at` and `skills.saved_rev`.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// The page of one skill.
struct SkillPage: View {
    let name: SkillName
    let context: ScreenContext
    @State private var editing: Bool
    @State private var saved: SkillSaved?
    @State private var start: PageChatStart
    @State private var goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?
    /// The form of the edit, made from the skill as the page showed it when
    /// the edit began, and kept while it lasts.
    @State private var forms = SkillFormHolder()

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .skill) { route, _, context in
        guard case .skill(let name) = route else { return AnyView(EmptyView()) }
        return AnyView(
            SkillPage(name: name, context: context)
                .id(SkillPageId(name: name, source: ObjectIdentifier(context.source))))
    }

    init(name: SkillName, context: ScreenContext) {
        self.name = name
        self.context = context
        _editing = State(initialValue: context.local["skills.editing"] == .bool(true))
        _saved = State(initialValue: skillsLocalSave(context.local))
        _start = State(
            initialValue: PageChatStart(
                on: .skill(name), acts: context.acts, navigation: context.navigation))
        _goBack = State(initialValue: context.acts?.control(for: Calls.skillGoBack))
    }

    var body: some View {
        let loader = context.source.loader
        let params = SkillGetParams(name: name)
        let state = skillPageState(
            loader.state(Calls.skillGet, params), saved: saved,
            sessions: context.source.store.sessions, now: context.now(), zone: context.zone)
        Group {
            if editing, case .shown(let skill) = state.skill {
                SkillEditPage(
                    form: forms.form(editing: skill, in: context), context: context,
                    saved: { skillRev in
                        saved = SkillSaved(at: context.now(), skillRev: skillRev)
                        forms.form = nil
                        editing = false
                    },
                    removed: { context.navigation.openTop(.skills) },
                    cancel: {
                        forms.form = nil
                        editing = false
                    })
            } else {
                shownPage(state)
            }
        }
        .holdingRead(Calls.skillGet, params, in: loader)
        .holdingJobs(in: loader)
        .readingAgain(
            after: [
                goBack?.state, start.control?.state, forms.form?.save?.state,
                forms.form?.remove?.state,
            ]
        ) { tryAgain() }
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            start.control?.leave()
            goBack?.leave()
        }
    }

    private func shownPage(_ state: SkillPageState) -> some View {
        PlacePage(
            title: { RecordTextView(skillName(name), role: .pageTitle) },
            back: {
                SkillsBack(
                    words: SkillsWords.skills, route: .skills, navigation: context.navigation)
            },
            lead: {
                if case .shown(let skill) = state.skill {
                    MarkedTextView(
                        skill.description, role: .lead, outsideLabel: ShellWords.fromOutside)
                }
            }
        ) {
            SkillsShown(read: state.skill, tryAgain: tryAgain) { skill in
                if let saved = skill.saved {
                    SkillSavedNotice(
                        words: saved, name: name, to: skill.goBackTo, goBack: goBack,
                        zone: context.zone)
                }
                SkillAboutSheet(name: name, skill: skill, context: context)
                instructions(skill)
                SkillChatBox(name: name, start: start, zone: context.zone)
                    .off(context.acts == nil ? ActWords.notRunning : nil)
            }
        }
    }

    /// The sheet "How it's done": the skill's text, since when it reads so,
    /// and "Edit".
    private func instructions(_ skill: SkillShown) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            HStack(alignment: .center, spacing: Space.blocks) {
                Phrase(SkillsWords.howItsDone, .skillSheetTitle)
                if let changed = skill.changed { Phrase(changed, .note) }
                Spacer(minLength: Space.blocks)
                // The reader's page draws its controls too, turned off.
                Button(action: { editing = true }) {
                    Text(verbatim: SkillsWords.edit.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .off(whyEditIsOff(skill))
            }
            if skill.lines.allSatisfy({ $0.mark == .same }) {
                WrittenText(
                    skill.text, roles: .written(body: .skillText),
                    outsideLabel: ShellWords.fromOutside
                ) { lines(skill) }
            } else {
                lines(skill)
            }
        }
        .onWhiteSheet(padding: Space.cards)
    }

    /// Why "Edit" takes no press, or nil when it does: an edit starts from
    /// the whole text, so not when only its start came.
    private func whyEditIsOff(_ skill: SkillShown) -> AppWords? {
        if context.acts == nil { return ActWords.notRunning }
        return skill.mayEdit ? nil : SkillsWords.onlyItsStartCame
    }

    /// The skill's text line by line in a code box, each line marked as it
    /// changed: after a save, and for a text not formatted.
    private func lines(_ skill: SkillShown) -> some View {
        CodeBox {
            ForEach(Array(skill.lines.enumerated()), id: \.offset) { _, line in
                SkillsChangeLine(line: line)
            }
        }
    }

    private func tryAgain() {
        let loader = context.source.loader
        let params = SkillGetParams(name: name)
        Task { await loader.tryAgain(Calls.skillGet, params) }
    }
}

/// The rows under a skill's name: where it was used last, who wrote it, the
/// jobs that work by it, and that it had no trial, when it had none.
private struct SkillAboutSheet: View {
    let name: SkillName
    let skill: SkillShown
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch skill.lastUse {
            case nil: EmptyView()
            case .never:
                NameValue(SkillsWords.lastUsed) { Phrase(SkillsWords.neverUsed, .pairValue) }
            case .used(let day, in: let chat, opens: let route):
                NameValue(SkillsWords.lastUsed) { used(day, in: chat, opens: route) }
            }
            NameValue(SkillsWords.writtenByRow) {
                ShownValueView(skill.writtenBy, role: .pairValue)
            }
            let users = jobsUsing(
                skill: name, in: context.source.loader.state(Calls.jobList, JobListParams()))
            if !users.isEmpty {
                NameValue(JobsWords.usedBy) { JobsUsersNames(users: users, context: context) }
            }
            if skill.notTried {
                NameValue(SkillsWords.trialRow) { Phrase(SkillsWords.noTrial, .pairValue) }
            }
        }
        .onWhiteSheet(padding: Space.cards)
    }

    /// "Tuesday in" and the chat's name, which opens the chat.
    private func used(_ day: AppWords, in chat: SideChatName?, opens route: Route) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
            Phrase(day, .pairValue)
            if let chat {
                Phrase(SkillsWords.inTheChat, .pairValue)
                Button(action: { context.navigation.open(route) }) {
                    ChatsInOrderChatName(name: chat, role: .rowLink)
                }
                .buttonStyle(.press(.link))
                .disabled(!context.opens(route))
            }
        }
    }
}

/// What tells two skill pages apart: the skill, and the source drawn from.
private struct SkillPageId: Hashable {
    let name: SkillName
    let source: ObjectIdentifier
}

/// The form of an edit, made once when the edit begins.
@MainActor private final class SkillFormHolder {
    var form: SkillForm?

    func form(editing skill: SkillShown, in context: ScreenContext) -> SkillForm {
        if let form { return form }
        let made = SkillForm(editing: skill, with: context.acts)
        made.isAskingToRemove = context.local["skills.removing"] == .bool(true)
        form = made
        return made
    }
}

/// A save a fixture writes for what only the view holds: its time and its
/// mark.
private func skillsLocalSave(_ local: [String: Json]) -> SkillSaved? {
    guard case .string(let time) = local["skills.saved_at"],
        case .string(let rev) = local["skills.saved_rev"],
        let at = ISO8601DateFormatter().date(from: time)
    else { return nil }
    return SkillSaved(at: at, skillRev: Rev(rawValue: rev))
}

/// After a save: what the page says about it, and the press that puts the
/// earlier text back.
private struct SkillSavedNotice: View {
    let words: AppWords
    let name: SkillName
    let to: Rev?
    let goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Notice(words) {
                if let to {
                    ActButton(
                        SkillsWords.goBackToEarlier, kind: .line, height: .small,
                        state: skillsButtonState(goBack)
                    ) {
                        if let goBack { press(goBack, to: to) }
                    }
                    .disabled(goBack == nil)
                }
            }
            if let to, let goBack {
                SkillsActAfter(control: goBack, zone: zone) { press(goBack, to: to) }
            }
        }
    }

    private func press(_ goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>, to: Rev) {
        Task { await goBack.press(SkillGoBackParams(name: name, to: to)) }
    }
}

/// The box whose message starts a chat with the skill named, the skill's
/// chip beside its round button, and the lines after the start.
private struct SkillChatBox: View {
    let name: SkillName
    @Bindable var start: PageChatStart
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Composer(
                SkillsWords.message, prompt: SkillsWords.usePrompt, text: $start.draft,
                onReturn: send,
                controls: {
                    RecordTextView(RecordText(name.rawValue), role: .said)
                        .padding(.horizontal, Space.blocks)
                        .padding(.vertical, Space.inControl)
                        .overlay(Capsule().strokeBorder(Palette.line))
                },
                send: {
                    SendButton(.send, SkillsWords.send, tip: ActWords.sendTip, action: send)
                        .disabled(!start.hasMessage || skillsButtonState(start.control) == .sending)
                })
            if let control = start.control {
                SkillsActAfter(
                    control: control, zone: zone, confirm: { await start.confirm() },
                    tryAgain: { await start.tryAgain() }
                ) { send() }
            }
        }
    }

    private func send() {
        Task { await start.send() }
    }
}

extension TextRole {
    /// A skill's text Lamplighter wrote, formatted on its page.
    fileprivate static let skillText = TextRole(.reading, Palette.ink)
    /// The title of the sheet that holds it.
    fileprivate static let skillSheetTitle = TextRole(.title, Palette.ink, heading: true)
}

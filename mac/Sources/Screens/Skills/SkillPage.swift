// The page of one skill, as one sheet: its name, how many chats used it, its
// text as the version in use holds it (formatted, when Lamplighter wrote it),
// and the box whose message starts a chat with the skill named. One that
// someone else wrote says where it came from and what it can reach before its
// text. Over the sheet stand its versions, the switch that turns it
// off, and the menu with "Edit" and "Delete". "Edit" turns the page into the
// skill's form; once saved, the page says so, marks what changed and offers
// the earlier text back. Which of these the page shows is the view's own, so
// a picture takes it from its fixture's `skills.editing`, `skills.version`,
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
    /// Whether its versions are shown, and the one opened at first.
    @State private var showsVersions: Bool
    private let versionOpened: Rev?
    @State private var saved: SkillSaved?
    @State private var start: PageChatStart
    @State private var goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?
    @State private var turn: ActControl<SkillSwitchParams, SkillSwitchReturns>?
    @State private var letOut: ActControl<SkillLetOutParams, SkillLetOutReturns>?
    /// Whether the skill's other texts are shown.
    @State private var showsFiles = false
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
        if case .string(let rev) = context.local["skills.version"] {
            versionOpened = Rev(rawValue: rev)
        } else {
            versionOpened = nil
        }
        _showsVersions = State(initialValue: versionOpened != nil)
        _saved = State(initialValue: skillsLocalSave(context.local))
        _start = State(
            initialValue: PageChatStart(
                on: .skill(name), acts: context.acts, navigation: context.navigation))
        _goBack = State(initialValue: context.acts?.control(for: Calls.skillGoBack))
        _turn = State(initialValue: context.acts?.control(for: Calls.skillSwitch))
        _letOut = State(initialValue: context.acts?.control(for: Calls.skillLetOut))
    }

    var body: some View {
        let loader = context.source.loader
        let params = SkillGetParams(name: name)
        let state = skillPageState(
            loader.state(Calls.skillGet, params), saved: saved, zone: context.zone)
        Group {
            if editing, case .shown(let skill) = state.skill {
                SkillEditPage(
                    form: forms.form(editing: skill, with: context.acts), context: context,
                    saved: { skillRev in
                        saved = SkillSaved(at: context.now(), skillRev: skillRev)
                        forms.form = nil
                        editing = false
                    },
                    cancel: {
                        forms.form = nil
                        editing = false
                    })
            } else if showsVersions, case .shown(let skill) = state.skill {
                SkillVersionsPage(
                    skill: skill, goBack: goBack, context: context, opened: versionOpened,
                    close: { showsVersions = false })
            } else {
                shownPage(state)
            }
        }
        .holdingRead(Calls.skillGet, params, in: loader)
        .holdingJobs(in: loader)
        .readingAgain(
            after: [
                goBack?.state, turn?.state, letOut?.state, start.control?.state,
                forms.form?.save?.state,
            ]
        ) { tryAgain() }
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            start.control?.leave()
            goBack?.leave()
            turn?.leave()
            letOut?.leave()
        }
    }

    private func shownPage(_ state: SkillPageState) -> some View {
        // The name heads the sheet, so the page itself has no title and its
        // controls stand beside the way back.
        PlacePage(
            title: { EmptyView() },
            back: {
                HStack(spacing: Space.blocks) {
                    SkillsBack(
                        words: SkillsWords.skills, route: .skills, navigation: context.navigation)
                    Spacer(minLength: Space.blocks)
                    if case .shown(let skill) = state.skill { controls(skill) }
                }
            },
            foot: {
                if case .shown = state.skill {
                    PageChatStartBox(SkillsWords.usePrompt, start: start, context: context) {
                        RecordTextView(RecordText(name.rawValue), role: .said)
                            .padding(.horizontal, Space.blocks)
                            .padding(.vertical, Space.inControl)
                            .overlay(Capsule().strokeBorder(Palette.line))
                    }
                }
            }
        ) {
            SkillsShown(read: state.skill, tryAgain: tryAgain) { skill in
                if let turn { PageActAfter(control: turn, pressAgain: nil) }
                if let saved = skill.saved {
                    SkillSavedNotice(
                        words: saved, name: name, to: skill.goBackTo, goBack: goBack)
                }
                sheet(skill)
            }
        }
    }

    /// Its versions, the switch, and the menu.
    private func controls(_ skill: SkillShown) -> some View {
        HStack(spacing: Space.blocks) {
            Button(action: { showsVersions = true }) {
                IconWords(icon: .clock, words: SkillsWords.itsVersions)
            }
            .buttonStyle(.canvas(.line, height: .small))
            Phrase(SkillsWords.useThisSkill, .note).accessibilityHidden(true)
            Toggle(isOn: Binding(get: { skill.on }, set: { flip(to: $0) })) {
                Text(verbatim: SkillsWords.useThisSkill.text)
            }
            .toggleStyle(.canvasSwitch)
            .off(turn == nil ? ActWords.notRunning : nil)
            .disabled(turn?.state.isAtAnEnd == false)
            SkillMenu(
                whyEditIsOff: whyEditIsOff(skill), edit: { editing = true },
                delete: context.canDelete(by: Calls.skillRemove)
                    ? { context.askToDelete(skill: name) } : nil)
        }
    }

    /// The switch shows the skill as the service has it: the act goes, and
    /// the read that follows moves it.
    private func flip(to on: Bool) {
        Task { await turn?.press(SkillSwitchParams(name: name, on: on)) }
    }

    /// The skill on its one sheet.
    private func sheet(_ skill: SkillShown) -> some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(skill.name, role: .skillName).accessibilityAddTraits(.isHeader)
                if let outside = skill.outside { SkillOriginLine(outside: outside) }
                if let used = skill.used { Phrase(used, .note) }
                if skill.keptHere, context.source.loader.hasPaidModel { onlyOnThisMac }
                SkillJobsLine(name: name, isOn: skill.on, context: context)
            }
            if let outside = skill.outside {
                SkillReachView(outside: outside)
                Phrase(SkillsWords.whatItSays, .partTitle)
            }
            instructions(skill)
            if !skill.files.isEmpty {
                if showsFiles { SkillWholeTexts(text: nil, files: skill.files) }
                TextLink(showsFiles ? SkillsWords.showLess : SkillsWords.readAllOfIt) {
                    showsFiles.toggle()
                }
            }
        }
        .onWhiteSheet()
    }

    /// That only models on this Mac may read it, and the press that lets every
    /// other one.
    private var onlyOnThisMac: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.blocks) {
                Phrase(SkillsWords.onlyOnThisMac, .note)
                ActButton(
                    SkillsWords.allowAllModels, kind: .line, height: .small,
                    state: skillsButtonState(letOut), action: allowAllModels
                )
                .disabled(letOut == nil)
            }
            if let letOut { PageActAfter(control: letOut, pressAgain: allowAllModels) }
        }
    }

    private func allowAllModels() {
        Task { await letOut?.press(SkillLetOutParams(name: name)) }
    }

    /// The skill's text: formatted when Lamplighter or the owner wrote it, in
    /// the box for outside text when someone else did, and line by line after
    /// a save.
    @ViewBuilder private func instructions(_ skill: SkillShown) -> some View {
        if skill.lines.contains(where: { $0.mark != .same }) {
            lines(skill)
        } else if skill.outside != nil {
            MarkedTextView(
                skill.text, role: .skillBody, outsideLabel: SkillsWords.someoneElseWrote)
        } else {
            WrittenText(
                skill.text, roles: .written(body: .skillBody), outsideLabel: ShellWords.fromOutside
            )
        }
    }

    /// Why "Edit" takes no press, or nil when it does: an edit starts from
    /// the whole text, so not when only its start came.
    private func whyEditIsOff(_ skill: SkillShown) -> AppWords? {
        if context.acts == nil { return ActWords.notRunning }
        return skill.mayEdit ? nil : SkillsWords.onlyItsStartCame
    }

    /// The skill's text line by line in a code box, each line marked as it
    /// changed.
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

/// The menu at the right of a skill's page. It is the Mac's own menu, as a
/// row's is.
private struct SkillMenu: View {
    let whyEditIsOff: AppWords?
    let edit: () -> Void
    /// None where the skill can't be deleted from here.
    let delete: (() -> Void)?

    var body: some View {
        Menu {
            editEntry.disabled(whyEditIsOff != nil)
            if let delete { DeleteEntry(ask: delete) }
        } label: {
            IconView(.more, size: .size16)
                .foregroundStyle(Palette.ink3)
                .padding(Space.related)
                .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .menuStyle(.button)
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .menuIndicator(.hidden)
        .fixedSize()
        .help(Text(verbatim: (whyEditIsOff ?? SkillsWords.more).text))
        .menuForVoiceOver(SkillsWords.more) {
            if whyEditIsOff == nil { editEntry }
            if let delete { DeleteEntry(ask: delete) }
        }
        .accessibilityHint(Text(verbatim: whyEditIsOff?.text ?? ""))
    }

    private var editEntry: some View {
        Button(SkillsWords.edit.text, action: edit)
    }
}

/// The jobs that work by the skill, each opening its page. While the skill is
/// off, that they won't run without it.
private struct SkillJobsLine: View {
    let name: SkillName
    let isOn: Bool
    let context: ScreenContext

    var body: some View {
        let users = jobsUsing(
            skill: name, in: context.source.loader.state(Calls.jobList, JobListParams()))
        if !users.isEmpty {
            if isOn {
                FlowRow(spacing: Space.related) {
                    Phrase(SkillsWords.usedByTheJobs, .note)
                    JobsUsersNames(users: users, context: context)
                }
            } else {
                JobsStopWithoutLine(skill: name, context: context)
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

    func form(editing skill: SkillShown, with acts: ActRunner?) -> SkillForm {
        if let form { return form }
        let made = SkillForm(editing: skill, with: acts)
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
                PageActAfter(control: goBack) { press(goBack, to: to) }
            }
        }
    }

    private func press(_ goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>, to: Rev) {
        Task { await goBack.press(SkillGoBackParams(name: name, to: to)) }
    }
}

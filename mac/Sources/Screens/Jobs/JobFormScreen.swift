// A new job from a form: every setting a job has on one page, then "Set up",
// which goes on to the confirmation. With "Check each run" on, the button is
// "Draft its check" instead, which is long work in the service, and once the
// draft is ready the page turns into its review. A draft left earlier opens
// straight at its review, and a job a chat proposed opens as the form filled in
// from it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The form for a new job, and its review.
struct JobFormScreen: View {
    let context: ScreenContext
    /// The draft left earlier that the page opens at, if any.
    let draft: String?
    @State private var flow: JobsFormFlow

    static let line = ViewLine(route: .jobForm) { route, _, context in
        guard case .jobForm(let draft) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobFormScreen(context: context, draft: draft).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, draft: String?) {
        self.context = context
        self.draft = draft
        // A form left while its check was drafted, or before it was sent,
        // opens as it was left.
        let forms = context.source.jobFormsLeft
        if let left = draft == nil ? forms.unsentNewJob : forms.form(drafting: draft) {
            _flow = State(initialValue: left)
            return
        }
        let flow = JobsFormFlow(
            store: context.source.store, acts: context.acts, navigation: context.navigation)
        // A draft the jobs' read already has opens at once, so the first
        // frame is its review; one read later opens when it arrives.
        if let left = Self.leftEarlier(draft, in: context) {
            flow.reopen(left)
        } else if let draft,
            let proposed = jobsProposal(draft, open: context.source.store.openQuestions)
        {
            flow.fill(fromProposal: proposed)
        }
        _flow = State(initialValue: flow)
    }

    /// The draft left earlier, once the jobs' read has it.
    private static func leftEarlier(_ draft: String?, in context: ScreenContext) -> JobDraft? {
        guard let draft,
            case .loaded(let list) = context.source.loader.state(Calls.jobList, JobListParams())
        else { return nil }
        return list.drafts.first { $0.draft == draft }
    }

    var body: some View {
        Group {
            if case .review(let draft) = flow.stage {
                JobFormReviewView(flow: flow, draft: draft, context: context, words: .newJob)
            } else {
                JobFormView(flow: flow, context: context)
            }
        }
        .pickLists()
        .holdingRead(Calls.jobList, JobListParams(), in: context.source.loader)
        .holdingModels(in: context.source.loader)
        .holdingAccounts(in: context.source.loader)
        .holdingSkills(in: context.source.loader)
        .onChange(of: Self.leftEarlier(draft, in: context)) { _, left in
            if let left { flow.reopen(left) }
        }
        .savingAtOnce(flow)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            flow.drafting?.leave()
            flow.saving?.leave()
            context.source.jobFormsLeft.pageLeft(flow)
        }
    }
}

/// The form itself.
private struct JobFormView: View {
    @Bindable var flow: JobsFormFlow
    let context: ScreenContext

    var body: some View {
        PlacePage(
            JobsWords.newJob,
            back: { BackLink(JobsWords.jobs) { context.navigation.back() } }
        ) {
            JobFormNameField(name: $flow.values.name)
            JobFormFields(flow: flow, context: context) {
                SettingsRow(
                    title: { Text(verbatim: JobFormWords.limits.text) },
                    control: { Phrase(jobsSameAsSettings, .pairValue) })
            }
            JobFormDraftingView(flow: flow)
            FlowRow(spacing: Space.blocks) {
                JobFormDraftButton(flow: flow, whenNoCheck: JobFormWords.setUp)
                Button(JobFormWords.cancel.text) { Task { await flow.cancel() } }
                    .buttonStyle(.canvas(.line))
                    .keyboardShortcut(.cancelAction)
            }
        }
    }
}

/// A new job's name, which its id is made from. A change keeps its id, so
/// only the new job's form has it.
private struct JobFormNameField: View {
    @Binding var name: String

    var body: some View {
        LabelledPart(JobFormWords.name) {
            VStack(alignment: .leading, spacing: Space.related) {
                TextField(text: $name, prompt: Text(verbatim: "")) {
                    Text(verbatim: JobFormWords.name.text)
                }
                .accessibilityLabel(Text(verbatim: JobFormWords.name.text))
                .fieldLook()
                .emptyWords(JobFormWords.nameExample, isEmpty: name.isEmpty)
                // Typed but with nothing an id is made from, say so here,
                // beside the field, as well as on the button.
                if !name.isEmpty, !jobsNameMakesAnId(name) {
                    Phrase(JobsWords.nameItFirst, .note)
                } else {
                    Phrase(JobFormWords.nameNote, .note)
                }
            }
        }
    }
}

/// The settings a job's form has, new or a change: what to do, its skill,
/// when, the reply, the accounts it may use, and the permission mode, with the page's
/// own rows under it.
struct JobFormFields<Safeguards: View>: View {
    @Bindable var flow: JobsFormFlow
    let context: ScreenContext
    let safeguards: Safeguards

    init(
        flow: JobsFormFlow, context: ScreenContext, @ViewBuilder safeguards: () -> Safeguards
    ) {
        self.flow = flow
        self.context = context
        self.safeguards = safeguards()
    }

    var body: some View {
        LabelledPart(JobFormWords.whatToDo) {
            VStack(alignment: .leading, spacing: Space.related) {
                TextEditor(text: $flow.values.brief)
                    .textAreaLook(lines: 3)
                    .accessibilityLabel(Text(verbatim: JobFormWords.whatToDo.text))
                Phrase(JobFormWords.whatToDoExample, .note)
            }
        }
        if context.memoryOffered.contains("skills") {
            JobSkillPart(flow: flow, context: context)
        }
        SettingsGroup(JobFormWords.when) {
            SettingsRow(
                title: { title(JobFormWords.runs) },
                control: {
                    JobFormScheduleControl(schedule: $flow.values.schedule)
                })
            SettingsRow(
                title: { title(JobFormWords.ifMissed) },
                detail: { title(JobFormWords.ifMissedDetail) }
            ) {
                JobFormPick(
                    name: JobFormWords.ifMissed,
                    value: $flow.values.catchUpHours,
                    choices: jobsChoices(
                        jobsCatchUpChoices, holding: flow.values.catchUpHours, words: jobsCatchUp))
            }
        }
        SettingsGroup(JobFormWords.theReply) {
            // The app pairs no phone, so only a job that answers on one paired
            // earlier has a choice to make.
            if flow.values.replyPlace == .phone {
                SettingsRow(
                    title: { title(JobFormWords.replyTo) },
                    control: {
                        JobFormPick(
                            name: JobFormWords.replyTo, value: $flow.values.replyPlace,
                            choices: jobsReplyChoices)
                    })
            }
            if context.source.loader.drawsPrivate(isOn: flow.values.isPrivate) {
                SettingsRow(
                    title: { title(JobFormWords.private) },
                    detail: { title(JobFormWords.privateDetail) }
                ) {
                    RowPrivateSwitch(
                        name: JobFormWords.private, isOn: $flow.values.isPrivate, context: context)
                }
            }
        }
        if context.memoryOffered.contains("connectors") {
            JobAccountsGroup(flow: flow, context: context)
        }
        SettingsGroup(JobFormWords.safeguards) {
            SettingsRow(
                title: { title(JobFormWords.mode) },
                detail: { title(JobFormWords.modeDetail) }
            ) {
                JobFormPick(
                    name: JobFormWords.mode, value: $flow.values.mode, choices: jobsModeChoices)
            }
            // Its repository's tests check a coding job's runs.
            if flow.values.repo == nil {
                SettingsRow(
                    title: { title(JobFormWords.checkEachRun) },
                    detail: { title(JobFormWords.checkEachRunDetail) }
                ) {
                    Toggle(isOn: $flow.values.isChecked) { title(JobFormWords.checkEachRun) }
                        .toggleStyle(.canvasSwitch)
                }
            }
            safeguards
        }
    }

    private func title(_ words: AppWords) -> Text {
        Text(verbatim: words.text)
    }
}

extension View {
    /// Goes on to save a draft of the form with nothing to read, once the
    /// press that sent the form made it.
    func savingAtOnce(_ flow: JobsFormFlow) -> some View {
        onChange(of: flow.draftToSaveAtOnce) { _, ready in
            if ready != nil { Task { await flow.setUp() } }
        }
    }
}

/// The button that sends the form to be drafted, working while it is.
struct JobFormDraftButton: View {
    let flow: JobsFormFlow
    /// What it says when there is no check to draft first.
    let whenNoCheck: AppWords

    private var words: AppWords {
        flow.needsACheck ? JobFormWords.draftItsCheck : whenNoCheck
    }

    var body: some View {
        ActButton(words, kind: .ink, state: flow.isDrafting ? .sending : .ready) {
            Task { await flow.draftItsCheck() }
        }
        .off(flow.whyDraftIsOff)
    }
}

/// From the press until the review, that the check is being drafted, with
/// what the long work is doing; after a failed drafting, or a form the
/// service did not take, why.
struct JobFormDraftingView: View {
    let flow: JobsFormFlow

    var body: some View {
        // A draft with no check to make is ready at once, so there is nothing to
        // say while it is made.
        if flow.isDrafting, flow.needsACheck {
            VStack(alignment: .leading, spacing: Space.related) {
                Outcome(.work, JobFormWords.drafting)
                if case .drafting(let work) = flow.stage, let line = work.line {
                    MarkedTextView(line, role: .note, outsideLabel: JobsWords.fromTheService)
                }
                Phrase(JobFormWords.canLeave, .note)
            }
        } else if let drafting = flow.drafting,
            let after = actAfter(
                drafting.state, canTryAgain: drafting.canTryAgain,
                proofNotPossible: drafting.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain]) { offer in
                switch offer {
                case .tryAgain: Task { await drafting.tryAgain() }
                case .pressAgain: Task { await flow.draftItsCheck() }
                case .seeWhatWasSaved, .openWorkingChat: break
                }
            }
        } else {
            failure
        }
    }

    @ViewBuilder private var failure: some View {
        switch flow.stage {
        case .draftFailed(let failure):
            VStack(alignment: .leading, spacing: Space.related) {
                Outcome(
                    .fail, flow.needsACheck ? JobFormWords.draftFailed : JobFormWords.notSaved)
                if let failure {
                    MarkedTextView(
                        failure.message, role: .note, outsideLabel: JobsWords.fromTheService)
                }
            }
        case .filling, .drafting, .review:
            EmptyView()
        }
    }
}

/// When the job runs: the days or how often, from a list, and each time of
/// day for a job that runs at some. A start the form has no fields for is
/// shown as it is, and where to change it.
private struct JobFormScheduleControl: View {
    @Binding var schedule: JobsFormSchedule

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if case .asItIs(let line) = schedule {
                JobsLineView(line, role: .pairValue)
                Phrase(JobFormWords.changeInAChat, .note)
            } else {
                picks
            }
            if timeDoesNotExist {
                Phrase(JobFormWords.timeDoesNotExist, .note)
            }
        }
    }

    private var picks: some View {
        HStack(spacing: Space.blocks) {
            let when = JobsLineView.drawn(jobsFormWhen(scheduleShown))
            PickButton(JobFormWords.runs, chosen: String(when.characters)) {
                Text(when)
            } entries: { close in
                ForEach(Array(jobsDayChoices.enumerated()), id: \.offset) { _, choice in
                    MenuEntry(choice.words, mark: chosen(days: choice.value)) {
                        schedule = .atTimes(time, days: choice.value)
                        close()
                    }
                }
                MenuRule()
                ForEach(Array(jobsEveryChoices.enumerated()), id: \.offset) { _, choice in
                    MenuEntry(
                        choice.words,
                        mark: schedule == .every(minutes: choice.value) ? .chosen : .none
                    ) {
                        schedule = .every(minutes: choice.value)
                        close()
                    }
                }
            }
            // An empty column would still take its space beside the pick.
            if !schedule.timeFields.isEmpty {
                VStack(alignment: .leading, spacing: Space.related) {
                    ForEach(schedule.timeFields.indices, id: \.self) { index in
                        JobTimeField(
                            time: Binding(
                                get: {
                                    // A field on its way out is drawn once more
                                    // after its time is gone.
                                    let times = schedule.timeFields
                                    return times.indices.contains(index) ? times[index] : ""
                                },
                                set: { schedule = schedule.changing(timeField: index, to: $0) }))
                    }
                }
            }
        }
    }

    /// A tick beside the days the job runs on now.
    private func chosen(days: [Weekday]?) -> MenuEntryMark {
        if case .atTimes(_, days) = schedule { return .chosen }
        return .none
    }

    /// The days part only, as the pick shows it; the time is in its field.
    private var scheduleShown: JobsFormSchedule {
        if case .atTimes(_, let days) = schedule { return .atTimes([], days: days) }
        return schedule
    }

    /// Whether the time typed is one no clock shows, such as "25:99".
    private var timeDoesNotExist: Bool {
        guard case .atTimes(let times, _) = schedule else { return false }
        return !times.allSatisfy(jobsTimeExists)
    }

    private var time: [String] {
        if case .atTimes(let times, _) = schedule, !times.isEmpty { return times }
        return ["09:00"]
    }
}

/// The time a job runs at, typed as the owner writes it. The form holds it as
/// the service reads it, "07:30", and what is no time as it was typed, so the
/// form can say so.
private struct JobTimeField: View {
    @Binding var time: String
    /// What the owner is typing. Nil once they are done, so the field then
    /// shows the time that was read from it.
    @State private var typed: String?
    @FocusState private var isTyping: Bool

    var body: some View {
        TextField(
            JobFormWords.timeOfDay.text,
            text: Binding(
                get: { typed ?? String(JobsLineView.drawn(jobsTimeShown(time)).characters) },
                set: { words in
                    typed = words
                    time = jobsTimeTyped(words) ?? words
                })
        )
        .fieldLook()
        .frame(width: 96)
        // A plain field does not take its name from its label.
        .accessibilityLabel(Text(verbatim: JobFormWords.timeOfDay.text))
        .focused($isTyping)
        .onChange(of: isTyping) {
            if !isTyping { typed = nil }
        }
    }
}

/// The form's own words.
enum JobFormWords {
    static let name: AppWords = "Name"
    static let nameExample: AppWords = "Invoices due this week"
    static let nameNote: AppWords =
        "The job is listed by it, written like invoices-due-this-week. A change to the job keeps it."
    static let whatToDo: AppWords = "What to do"
    static let whatToDoExample: AppWords =
        "For example: list the new invoices in my Downloads folder and say which are due this week."
    static let when: AppWords = "When"
    static let runs: AppWords = "Runs"
    static let timeOfDay: AppWords = "Time"
    static let timeDoesNotExist: AppWords =
        "Type a time of day like 7:30 AM."
    static let changeInAChat: AppWords = "Ask for a change of this in a chat."
    static let ifMissed: AppWords = "If a time is missed"
    static let ifMissedDetail: AppWords = "For example while the Mac sleeps"
    static let theReply: AppWords = "The reply"
    static let replyTo: AppWords = "Reply to"
    static let `private`: AppWords = "Private"
    static let privateDetail: AppWords =
        "A model on this Mac runs it, and replies stay on this Mac"
    static let safeguards: AppWords = "Safeguards"
    static let mode: AppWords = "Permission mode"
    static let modeDetail: AppWords = "How much it may do without asking. Nobody watches a job run."
    static let checkEachRun: AppWords = "Check each run"
    static let checkEachRunDetail: AppWords =
        "A check says if a run did its job. Drafting it takes a few minutes."
    static let limits: AppWords = "Limits for one run"
    static let draftItsCheck: AppWords = "Draft its check"
    static let setUp: AppWords = "Set up"
    static let cancel: AppWords = "Cancel"
    static let drafting: AppWords = "Drafting its check and trying it on planted answers"
    static let canLeave: AppWords =
        "This takes a few minutes. You can leave: it waits in Jobs until you save it."
    static let draftFailed: AppWords = "The check could not be drafted"
    static let notSaved: AppWords = "The job couldn't be saved"
}

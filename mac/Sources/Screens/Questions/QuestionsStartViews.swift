// The home page's starts on a repository, as "MainCode" and "MainReview"
// draw them. Two pills under the home page's composer choose a start; the
// chosen start draws the whole centre of the page. "Work on a repository"
// is a composer with chips for the repository and where the copy starts,
// and links under it. "Review a pull request" is a form, and needs no
// message. The repositories, and the copies to carry on in, are read while
// the start is drawn.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A pill under the home page's composer that chooses a start of this area.
struct QuestionsStartPill: View {
    let words: AppWords
    let name: String
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            Button {
                start.choose(name)
            } label: {
                Text(verbatim: words.text)
            }
            .buttonStyle(.pill)
        }
    }
}

/// The repositories in the settings, while the read of them is drawn.
@MainActor private func questionsRepos(_ context: ScreenContext) -> [Repo]? {
    guard case .loaded(let answer) = context.source.loader.state(Calls.repoList, RepoListParams())
    else { return nil }
    return answer.repos
}

/// A read this area's start draws from, opened while it is on the page.
private struct QuestionsReading: ViewModifier {
    let context: ScreenContext
    let copies: Bool

    func body(content: Content) -> some View {
        content
            .task {
                await context.source.loader.open(Calls.repoList, RepoListParams())
            }
            .task(id: copies) {
                if copies { await context.source.loader.open(Calls.copyList, CopyListParams()) }
            }
            .onDisappear {
                context.source.loader.close(Calls.repoList, RepoListParams())
                context.source.loader.close(Calls.copyList, CopyListParams())
            }
    }
}

/// The title of a start and the line under it, under the lamp.
private struct QuestionsStartTitle: View {
    let title: AppWords
    let lead: AppWords
    let context: ScreenContext

    var body: some View {
        Greeting(title, lamp: context.lamp.light.dot) {
            Text(verbatim: lead.text)
                .textStyle(.reading)
                .foregroundStyle(Palette.ink2)
                .frame(maxWidth: 520)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// "Work on a repository", drawn in the home page's centre while chosen.
struct QuestionsMainCodePart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var home

    var body: some View {
        if home?.chosen == QuestionsStartNames.code {
            QuestionsMainCode(context: context, home: home)
        }
    }
}

private struct QuestionsMainCode: View {
    let context: ScreenContext
    let home: HomeStart?
    @State private var start: QuestionsCodeStart
    @State private var carryOnOpen = false

    init(context: ScreenContext, home: HomeStart?) {
        self.context = context
        self.home = home
        _start = State(
            initialValue: QuestionsCodeStart(acts: context.acts, navigation: context.navigation))
    }

    var body: some View {
        VStack(spacing: Space.parts) {
            QuestionsStartTitle(
                title: QuestionsStartWords.code, lead: QuestionsStartWords.codeLead,
                context: context)
            if let repos = questionsRepos(context) {
                if let repo = start.repo(in: repos) {
                    QuestionsCodeComposer(start: start, repo: repo, repos: repos, context: context)
                    QuestionsStartAfter(
                        control: start.copy == nil ? start.start?.erased : start.carryOn?.erased,
                        pressAgain: { Task { await start.send(repos: repos) } },
                        tryAgain: { Task { await start.tryAgain() } },
                        seeWhatWasSaved: {
                            start.start?.seeWhatWasSaved()
                            start.carryOn?.seeWhatWasSaved()
                        })
                } else {
                    Phrase(QuestionsStartWords.noRepositories, .lead)
                        .multilineTextAlignment(.center)
                }
            }
            links
        }
        .modifier(QuestionsReading(context: context, copies: carryOnOpen))
        // Nothing is sent again on a page the owner left.
        .onDisappear {
            start.start?.leave()
            start.carryOn?.leave()
        }
    }

    /// The links under the composer, centred as the canvas draws them.
    private var links: some View {
        FlowRow(spacing: Space.cards) {
            TextLink(QuestionsStartWords.carryOn) { carryOnOpen.toggle() }
                .overlay(alignment: .topLeading) {
                    if carryOnOpen {
                        QuestionsCopyList(
                            copies: copiesToCarryOn, picked: start.copy?.id,
                            pick: { copy in
                                carryOnOpen = false
                                start.pickCopy(copy)
                            }, close: { carryOnOpen = false }
                        )
                        .fixedSize()
                        .offset(y: 30)
                    }
                }
                .zIndex(1)
            TextLink(QuestionsStartWords.review) { home?.choose(QuestionsStartNames.review) }
            if let open = questionsOpener(.repos, context: context) {
                TextLink(QuestionsStartWords.addRepository, action: open)
            }
        }
    }

    /// The copies to carry on in, once read; none while the read is out.
    private var copiesToCarryOn: [Copy] {
        guard
            case .loaded(let answer) = context.source.loader.state(
                Calls.copyList, CopyListParams())
        else { return [] }
        return questionsCopiesToCarryOn(answer.copies)
    }
}

/// The composer of "Work on a repository": the first message, the mode,
/// the repository's chip and where the copy starts, or the copy carried on
/// in, the private switch, and the round button.
private struct QuestionsCodeComposer: View {
    @Bindable var start: QuestionsCodeStart
    let repo: Repo
    let repos: [Repo]
    let context: ScreenContext
    @State private var repoListOpen = false
    @State private var startFromOpen = false

    var body: some View {
        let maySend = context.state.maySend(
            start.copy == nil ? Calls.codeStart.row : Calls.codeCarryOn.row,
            offered: context.source.store.facts)
        let sending = start.start?.state == .sending || start.carryOn?.state == .sending
        VStack(spacing: Space.blocks) {
            Composer(
                QuestionsStartWords.message, prompt: QuestionsStartWords.codePrompt,
                text: $start.draft, onReturn: send,
                controls: { controls },
                send: {
                    SendButton(.send, QuestionsStartWords.send, tip: ActWords.sendTip, action: send)
                        .disabled(!start.hasMessage || sending)
                }
            )
            .disabled(!maySend.sends)
            if start.privateIsHeld {
                Phrase(QuestionsStartWords.privateHeld, .note)
            }
        }
    }

    @ViewBuilder private var controls: some View {
        // A copy from before takes no mode: it starts in the owner's default.
        if start.copy == nil {
            QuestionsNewChatMode(mode: $start.mode, context: context)
        }
        if let copy = start.copy {
            Button {
                start.pickCopy(nil)
            } label: {
                HStack(spacing: Space.inControl) {
                    Text(verbatim: QuestionsStartWords.inCopy.text)
                    RecordTextView(RecordText(copy.id.rawValue, look: .mono), role: .switchLabel)
                }
            }
            .buttonStyle(.fixedChip)
            .accessibilityHint(Text(verbatim: QuestionsStartWords.newCopy.text))
        } else {
            repoChip
            startFromChip
        }
        HStack(spacing: Space.related) {
            Toggle(isOn: $start.isPrivate) {
                Text(verbatim: QuestionsStartWords.privateChat.text)
            }
            .toggleStyle(.canvasSwitch)
            .disabled(start.privateIsHeld)
            Text(verbatim: QuestionsStartWords.privateChat.text)
                .role(.switchLabel)
                .accessibilityHidden(true)
        }
    }

    private var repoChip: some View {
        Button {
            repoListOpen.toggle()
        } label: {
            RecordTextView(RecordText(repo.name), role: .switchLabel)
        }
        .buttonStyle(.chip)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.repositoryChip.text))
        .overlay(alignment: .bottomLeading) {
            if repoListOpen {
                QuestionsRepoList(
                    repos: repos, picked: repo.name,
                    pick: { name in
                        repoListOpen = false
                        start.pickRepo(name)
                    }, close: { repoListOpen = false }
                )
                .alignmentGuide(.bottom) { $0[.bottom] + questionsListLift }
                .fixedSize()
            }
        }
    }

    private var startFromChip: some View {
        Button {
            startFromOpen.toggle()
        } label: {
            HStack(spacing: Space.inControl) {
                Text(verbatim: QuestionsStartWords.from.text)
                RecordTextView(
                    RecordText(start.base ?? repo.defaultBranch, look: .mono), role: .switchLabel)
            }
        }
        .buttonStyle(.chip)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.startFromChip.text))
        .overlay(alignment: .bottomLeading) {
            if startFromOpen {
                QuestionsBranchList(
                    heading: QuestionsStartWords.startFrom, defaultBranch: repo.defaultBranch,
                    chosen: start.base,
                    pick: { base in
                        startFromOpen = false
                        start.base = base
                    }, close: { startFromOpen = false }
                )
                .alignmentGuide(.bottom) { $0[.bottom] + questionsListLift }
                .fixedSize()
            }
        }
    }

    private func send() {
        Task { await start.send(repos: repos) }
    }
}

/// "Review a pull request", drawn in the home page's centre while chosen.
struct QuestionsMainReviewPart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var home

    var body: some View {
        if home?.chosen == QuestionsStartNames.review {
            QuestionsMainReview(context: context)
        }
    }
}

private struct QuestionsMainReview: View {
    let context: ScreenContext
    @State private var review: QuestionsReviewStart

    init(context: ScreenContext) {
        self.context = context
        let review = QuestionsReviewStart(acts: context.acts, navigation: context.navigation)
        // A picture shows the number as typed; the app's own `local` holds none.
        if case .string(let typed) = context.local[QuestionsLocalNames.pullTyped] {
            review.pullTyped = typed
        }
        _review = State(initialValue: review)
    }

    var body: some View {
        VStack(spacing: Space.parts) {
            QuestionsStartTitle(
                title: QuestionsStartWords.review, lead: QuestionsStartWords.reviewLead,
                context: context)
            if let repos = questionsRepos(context) {
                if let repo = review.repo(in: repos) {
                    QuestionsReviewForm(
                        review: review, repo: repo,
                        reviewable: QuestionsReviewStart.reviewable(repos), repos: repos,
                        context: context)
                    QuestionsStartAfter(
                        control: review.control?.erased,
                        pressAgain: { Task { await review.start(repos: repos) } },
                        tryAgain: { Task { await review.tryAgain() } },
                        seeWhatWasSaved: { review.control?.seeWhatWasSaved() })
                } else {
                    Phrase(QuestionsStartWords.noReviewable, .lead)
                        .multilineTextAlignment(.center)
                }
            }
        }
        .modifier(QuestionsReading(context: context, copies: false))
        .onDisappear { review.control?.leave() }
    }
}

/// The review's form: the repository, the pull request's number, and the
/// branch it is compared with, then the button.
private struct QuestionsReviewForm: View {
    @Bindable var review: QuestionsReviewStart
    let repo: Repo
    let reviewable: [Repo]
    let repos: [Repo]
    let context: ScreenContext
    @State private var repoListOpen = false
    @State private var againstOpen = false

    var body: some View {
        let maySend = context.state.maySend(
            Calls.codeReview.row, offered: context.source.store.facts)
        VStack(alignment: .leading, spacing: Space.inControl) {
            RowList {
                ListRow {
                    Text(verbatim: QuestionsStartWords.repository.text)
                } trailing: {
                    repoPick
                }
                ListRow {
                    Text(verbatim: QuestionsStartWords.pullRequest.text)
                } trailing: {
                    TextField(
                        text: $review.pullTyped,
                        prompt: Text(verbatim: QuestionsStartWords.pullNumber.text)
                    ) {
                        Text(verbatim: QuestionsStartWords.pullNumber.text)
                    }
                    .monoFieldLook()
                    .frame(width: 96)
                    .onSubmit(start)
                }
                ListRow {
                    Text(verbatim: QuestionsStartWords.against.text)
                } detail: {
                    Text(verbatim: QuestionsStartWords.againstDetail.text)
                } trailing: {
                    againstPick
                }
            }
            HStack {
                Spacer(minLength: 0)
                ActButton(
                    QuestionsStartWords.startReview, kind: .ink,
                    state: review.control?.state == .sending ? .sending : .ready, action: start
                )
                .disabled(!review.canStart(repos: repos) || !maySend.sends)
            }
            .padding(.top, Space.related)
        }
        .padding(.top, Space.related)
        .padding(.horizontal, Space.cards)
        .padding(.bottom, Space.inCard)
        .background(
            RoundedRectangle(cornerRadius: Radius.card).fill(Palette.bg).dropShadow(.card)
        )
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }

    private var repoPick: some View {
        Button {
            repoListOpen.toggle()
        } label: {
            RecordTextView(RecordText(repo.name), role: .pairValue)
        }
        .buttonStyle(.pick)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.repository.text))
        .overlay(alignment: .topTrailing) {
            if repoListOpen {
                QuestionsRepoList(
                    repos: reviewable, picked: repo.name,
                    pick: { name in
                        repoListOpen = false
                        review.pickRepo(name)
                    }, close: { repoListOpen = false }
                )
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(1)
    }

    private var againstPick: some View {
        Button {
            againstOpen.toggle()
        } label: {
            RecordTextView(
                RecordText(review.against ?? repo.defaultBranch, look: .mono), role: .pairValue)
        }
        .buttonStyle(.pick)
        .accessibilityLabel(Text(verbatim: QuestionsStartWords.against.text))
        .overlay(alignment: .topTrailing) {
            if againstOpen {
                QuestionsBranchList(
                    heading: QuestionsStartWords.compareWith, defaultBranch: repo.defaultBranch,
                    chosen: review.against,
                    pick: { branch in
                        againstOpen = false
                        review.against = branch
                    }, close: { againstOpen = false }
                )
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(1)
    }

    private func start() {
        Task { await review.start(repos: repos) }
    }
}

/// The list of repositories, the one in use ticked.
private struct QuestionsRepoList: View {
    let repos: [Repo]
    let picked: String
    let pick: (String) -> Void
    let close: () -> Void

    var body: some View {
        PageMenu(close: close) {
            ForEach(repos, id: \.name) { repo in
                QuestionsMenuRow(isChosen: repo.name == picked, action: { pick(repo.name) }) {
                    RecordTextView(RecordText(repo.name), role: .pairValue)
                }
            }
        }
    }
}

/// Where a copy starts or what a review compares with: the default
/// branch, or a branch or commit typed in.
private struct QuestionsBranchList: View {
    let heading: AppWords
    let defaultBranch: String
    /// Nil: the default branch.
    let chosen: String?
    let pick: (String?) -> Void
    let close: () -> Void
    @State private var typed = ""

    var body: some View {
        PageMenu(width: .wide, close: close) {
            MenuHeading(heading)
            QuestionsMenuRow(isChosen: chosen == nil, action: { pick(nil) }) {
                HStack(spacing: Space.related) {
                    Text(verbatim: QuestionsStartWords.defaultBranch.text)
                    RecordTextView(RecordText(defaultBranch, look: .mono), role: .pairValue)
                }
            }
            MenuRule()
            HStack(spacing: Space.related) {
                TextField(
                    text: $typed,
                    prompt: Text(verbatim: QuestionsStartWords.branchOrCommit.text)
                ) {
                    Text(verbatim: QuestionsStartWords.branchOrCommit.text)
                }
                .monoFieldLook()
                .onSubmit(useTyped)
                Button(action: useTyped) { Text(verbatim: QuestionsStartWords.use.text) }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(.horizontal, Space.blocks)
            .padding(.vertical, Space.related)
        }
        .onAppear { typed = chosen ?? "" }
    }

    private func useTyped() {
        let branch = typed.trimmingCharacters(in: .whitespaces)
        guard !branch.isEmpty else { return }
        pick(branch == defaultBranch ? nil : branch)
    }
}

/// The copies a coding chat can carry on in, the one picked ticked.
private struct QuestionsCopyList: View {
    let copies: [Copy]
    let picked: WorkspaceId?
    let pick: (Copy?) -> Void
    let close: () -> Void

    var body: some View {
        PageMenu(width: .wide, close: close) {
            MenuHeading(QuestionsStartWords.carryOnHeading)
            if copies.isEmpty {
                Phrase(QuestionsStartWords.noCopies, .note)
                    .padding(.horizontal, Space.blocks)
                    .padding(.vertical, Space.related)
            }
            ForEach(copies, id: \.id) { copy in
                QuestionsMenuRow(isChosen: copy.id == picked, action: { pick(copy) }) {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        HStack(spacing: Space.related) {
                            RecordTextView(RecordText(copy.repo), role: .pairValue)
                            RecordTextView(RecordText(copy.id.rawValue, look: .mono), role: .note)
                        }
                        if copy.private || copy.readOutside {
                            HStack(spacing: Space.blocks) {
                                if copy.private { Phrase(QuestionsStartWords.privateCopy, .note) }
                                if copy.readOutside {
                                    Phrase(QuestionsStartWords.readOutside, .note)
                                }
                            }
                        }
                    }
                }
            }
            if picked != nil {
                MenuRule()
                MenuEntry(QuestionsStartWords.newCopy) { pick(nil) }
            }
        }
    }
}

/// A row of a menu that names a record's text: what it shows, and a tick
/// when it is the one chosen. The design's menu entry draws only the app's
/// own words.
private struct QuestionsMenuRow<Label: View>: View {
    let isChosen: Bool
    let action: () -> Void
    @ViewBuilder let label: Label

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                label.frame(maxWidth: .infinity, alignment: .leading)
                if isChosen {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }
}

/// Under a start, once it is past its press: the lines after the act with
/// the presses they offer. No start of this area asks for a confirmation.
private struct QuestionsStartAfter: View {
    let control: (state: ActState, canTryAgain: Bool, proofNotPossible: Bool)?
    let pressAgain: () -> Void
    let tryAgain: () -> Void
    let seeWhatWasSaved: () -> Void

    var body: some View {
        if let control,
            let after = startAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: pressAgain()
                case .tryAgain: tryAgain()
                case .seeWhatWasSaved: seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}

extension ActControl {
    /// What the lines after an act read from it.
    fileprivate var erased: (state: ActState, canTryAgain: Bool, proofNotPossible: Bool) {
        (state, canTryAgain, proofNotPossible)
    }
}

/// How far a list opened from a chip in the composer stands above the
/// chip's foot, so it sits over the composer, as the list of modes does.
private let questionsListLift: CGFloat = 96

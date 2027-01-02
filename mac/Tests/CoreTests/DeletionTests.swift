// Deleting a job, a draft, a folder, a skill, a fact, a comment or an
// artifact: one yes sends the one act for it, and the page of what is gone
// gives way to the page that listed it. The window holds one question at a
// time, only over the source it was asked in.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let watch = JobId(rawValue: "release-watch")
private let larkspur = Folder(
    id: FolderId(rawValue: "fld_made_up_1"), name: "Larkspur", sessions: 2)
private let invoices = SessionId(rawValue: "ses_made_up_1")
private let plan = ArtifactId(rawValue: "a-00000000000a")
private let tea = MarkedText(text: "Tea, not coffee", source: .you, unseen: [], cut: false)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// What the owner's yes sends: the act's name and its params.
@MainActor private func sent(
    _ make: (ActRunner) -> any Deletion
) async -> (method: Json?, params: [String: Json]) {
    let rig = ActRig(capabilities: [
        "link", "jobs", "job_edit", "folders", "skills", "memory", "artifacts",
    ])
    let farEnd = await rig.link.connect()
    let deletion = make(rig.runner)
    async let pressed: Void = deletion.delete()
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("job_running", kind: .conflict)))
    await pressed
    return (line["method"], params(line))
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneYesSendsTheOneActForEachKind() async {
    let job = await sent { deletion(ofJob: watch, acts: $0) }
    #expect(job.method == .string("job.remove"))
    #expect(
        job.params == ["job": .string("release-watch"), "request_id": .string("made-up-id-1")])
    let draft = JobsDraftRow(
        draft: "drf_1", opens: .jobForm(draft: "drf_1"), name: RecordText("Bins"),
        words: "Not saved: check not read yet", isHeld: true)
    let check = await sent {
        deletion(ofCheck: watch, named: RecordText("The lease"), acts: $0)
    }
    #expect(check.method == job.method && check.params == job.params)
    let unsaved = await sent { deletion(ofJobDraft: draft, acts: $0) }
    #expect(unsaved.method == .string("job.discard_draft"))
    #expect(
        unsaved.params == ["draft": .string("drf_1"), "request_id": .string("made-up-id-1")])
    let folder = await sent { deletion(ofFolder: larkspur, acts: $0) }
    #expect(folder.method == .string("folder.remove"))
    #expect(
        folder.params == [
            "folder": .string("fld_made_up_1"), "request_id": .string("made-up-id-1"),
        ])
    let skill = await sent { deletion(ofSkill: SkillName(rawValue: "trip-plans"), acts: $0) }
    #expect(skill.method == .string("skill.remove"))
    #expect(
        skill.params == ["name": .string("trip-plans"), "request_id": .string("made-up-id-1")])
    let fact = await sent {
        deletion(
            ofFact: MemoryId(rawValue: "mem_1"), saying: tea, acts: $0)
    }
    #expect(fact.method == .string("memory.forget"))
    #expect(fact.params["memory"] == .string("mem_1"))
    let comment = await sent {
        deletion(ofComment: CommentId(rawValue: "c-1"), saying: tea, acts: $0)
    }
    #expect(comment.method == .string("artifact.comment_delete"))
    #expect(comment.params["comment"] == .string("c-1"))
    let picnic = Artifact(
        id: plan, type: .document, title: "Picnic plan", keptHere: false, outside: false,
        version: 1)
    let artifact = await sent { deletion(ofArtifact: picnic, acts: $0) }
    #expect(artifact.method == .string("artifact.delete"))
    #expect(artifact.params["artifact"] == .string(plan.rawValue))
}

@MainActor private func removal(
    withPage: Bool, _ answer: JobRemoveReturns
) async -> (params: [String: Json], JobDeletion, DeletionAsked, Navigation) {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (window, navigation) = (DeletionAsked(), Navigation(top: .jobs))
    navigation.open(.jobHow(watch))
    let deletion = JobDeletion(watch, acts: rig.runner)
    window.ask(deletion, acts: rig.runner)
    deletion.withPage = withPage
    async let pressed: Void = deletion.delete()
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), answer))
    await pressed
    window.came(to: deletion.state, navigation: navigation)
    return (params(line), deletion, window, navigation)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theJobsPageGoesWithItOnlyWhenTheOwnerSaysSo() async {
    let alone = await removal(withPage: false, JobRemoveReturns(atPos: 2))
    #expect(alone.params["with_page"] == nil && alone.1.leftBehind == nil)
    let both = await removal(withPage: true, JobRemoveReturns(atPos: 2))
    #expect(both.params["with_page"] == .bool(true))
    #expect(both.3.trail == [.jobs])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aPageThatCouldNotGoWithItsJobIsSaidBeforeTheQuestionCloses() async {
    let (_, deletion, window, navigation) = await removal(
        withPage: true, JobRemoveReturns(pageStays: true, atPos: 2))
    #expect(deletion.leftBehind?.text.contains("still in Artifacts") == true)
    #expect(navigation.trail == [.jobs])
    window.cancel()
    #expect(deletion.control.state == .done)
}

@Test func onlyAPageOrASheetCanGoWithItsJob() {
    #expect(JobDeletionWords.also(.page) == "Also delete its page")
    #expect(JobDeletionWords.also(.sheet) == "Also delete its sheet")
    #expect(JobDeletionWords.also(.document) == nil)
}

@MainActor @Test func onlyAChatTakesItsChecksWithIt() throws {
    let runner = ActRig().runner
    let chat: Session = try chatRecord(sessionJSON())
    #expect(ChatDelete(of: chat, in: Store(), acts: runner).chats == [chat.id])
    #expect(deletion(ofJob: watch, acts: runner).chats.isEmpty)
}

@MainActor @Test func theQuestionNamesTheKindAndWhatStays() {
    let asked = deletion(ofJob: watch, acts: ActRig().runner)
    #expect(asked.thing.question == "Delete this job?")
    #expect(asked.name == .record(RecordText("Release watch")))
    #expect(asked.notYet == nil)
    #expect(Deletable.jobDraft("drf_1", isChange: false).question == "Delete this unsaved job?")
    #expect(Deletable.jobDraft("drf_1", isChange: true).question == "Delete this unsaved change?")
    let folder = { (chats: Int) in Deletable.folder(larkspur.id, chats: chats).consequence }
    let back = "You can bring it back for 30 days."
    #expect(folder(0).text == back)
    #expect(folder(1).text == "Its chat is kept and goes back to the list. " + back)
    #expect(folder(2).text == "Its 2 chats are kept and go back to the list. " + back)
}

@MainActor @Test func onlyWhatIsKeptSaysThatItCanComeBack() {
    let kept: [Deletable] = [
        .chat(invoices), .folder(larkspur.id, chats: 1), .skill(SkillName(rawValue: "trip-plans")),
        .fact(MemoryId(rawValue: "mem_1")), .job(watch), .comment(CommentId(rawValue: "c-1")),
        .artifact(plan, .document),
    ]
    let gone: [Deletable] = [.jobDraft("drf_1", isChange: false), .everythingDeleted]
    for thing in kept {
        #expect(thing.consequence.text.hasSuffix("You can bring it back for 30 days."))
    }
    for thing in gone { #expect(thing.consequence.text.contains("This can't be undone.")) }
    #expect(kept.allSatisfy { $0.yes == "Delete" })
    #expect(Deletable.everythingDeleted.yes == "Empty")
}

@MainActor @Test func thePageOfWhatIsGoneGivesWayToThePageThatListedIt() {
    let navigation = Navigation(top: .jobs)
    navigation.open(.job(watch))
    // Another job went, and a job from a list: the page shown stays.
    navigation.deleted(.job(JobId(rawValue: "another-job")))
    navigation.deleted(.folder(larkspur.id, chats: 0))
    #expect(navigation.current == .job(watch))
    navigation.deleted(.job(watch))
    #expect(navigation.trail == [.jobs])
    // Opened at one of its runs, it is the same job.
    navigation.open(.job(watch, result: OccurrenceKey(rawValue: "release-watch@9")))
    navigation.deleted(.job(watch))
    #expect(navigation.trail == [.jobs])
    navigation.openTop(.skill(SkillName(rawValue: "trip-plans")))
    navigation.deleted(.skill(SkillName(rawValue: "trip-plans")))
    #expect(navigation.trail == [.skills])
    navigation.openTop(.folder(larkspur.id))
    navigation.deleted(.folder(larkspur.id, chats: 2))
    #expect(navigation.trail == [.home])
}

@MainActor @Test func aDeletedArtifactLeavesItsChatOnThePage() {
    let navigation = Navigation(top: .home)
    navigation.open(.chat(invoices))
    navigation.openChatPanel(.artifact(invoices, plan))
    navigation.deleted(.artifact(ArtifactId(rawValue: "a-00000000000b"), .page))
    #expect(navigation.current == .artifact(invoices, plan))
    navigation.deleted(.artifact(plan, .page))
    #expect(navigation.trail == [.home, .chat(invoices)])
}

@MainActor @Test func theWindowAsksOneQuestionUntilTheOwnerCancels() {
    let rig = ActRig()
    let window = DeletionAsked.of(Navigation(), local: [:])
    #expect(window.shown(acts: rig.runner) == nil)
    window.ask(deletion(ofFolder: larkspur, acts: rig.runner), acts: rig.runner)
    window.ask(deletion(ofJob: watch, acts: rig.runner), acts: rig.runner)
    #expect(window.shown(acts: rig.runner)?.thing == .job(watch))
    // The trial copy has jobs of its own, also under the same name.
    #expect(window.shown(acts: ActRig().runner) == nil)
    #expect(window.shown(acts: nil) == nil)
    window.cancel()
    #expect(window.shown(acts: rig.runner) == nil)
}

/// The question a window asks about the job, on the job's own page.
@MainActor private func askedOnItsPage(
    _ rig: ActRig
) -> (window: DeletionAsked, navigation: Navigation, job: any Deletion) {
    let navigation = Navigation(top: .jobs)
    navigation.open(.job(watch))
    let window = DeletionAsked.of(navigation, local: [:])
    let job = deletion(ofJob: watch, acts: rig.runner)
    window.ask(job, acts: rig.runner)
    return (window, navigation, job)
}

@MainActor private func state(of deletion: some Deletion) -> ActState { deletion.control.state }

@MainActor @Test(.timeLimit(.minutes(1))) func aYesOnItsWayCannotBeCancelled() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (window, navigation, job) = askedOnItsPage(rig)
    let pressed = Task { await job.delete() }
    let line = await sentCall(farEnd)
    window.cancel()
    window.came(to: state(of: job), navigation: navigation)
    #expect(window.shown(acts: rig.runner)?.thing == .job(watch))
    await farEnd.write(resultLine(callNumber(line), JobRemoveReturns(atPos: 43)))
    await pressed.value
    window.came(to: state(of: job), navigation: navigation)
    #expect(window.shown(acts: rig.runner) == nil)
    #expect(navigation.trail == [.jobs])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func withNoAnswerTheQuestionStaysUntilTheOwnerClosesItOrLooks() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (window, navigation, job) = askedOnItsPage(rig)
    let pressed = Task { await job.delete() }
    _ = await sentCall(farEnd)
    await farEnd.close()
    await pressed.value
    #expect(state(of: job) == .notConfirmed)
    window.came(to: state(of: job), navigation: navigation)
    #expect(window.shown(acts: rig.runner)?.thing == .job(watch))
    // "See what was saved" shows the page behind the question. Nobody knows
    // that the job is gone, so its page stays.
    window.came(to: .ended(.forgotten), navigation: navigation)
    #expect(window.shown(acts: rig.runner) == nil)
    #expect(navigation.current == .job(watch))

    window.ask(job, acts: rig.runner)
    window.cancel()
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test func aChatDeletedElsewhereIsAskedAboutNoMore() {
    let rig = ActRig()
    let (window, store, _) = askedAboutAChat(rig)
    #expect(window.shown(acts: rig.runner)?.thing == .chat(invoices))
    tell(store, gone, at: 43)
    #expect(window.shown(acts: rig.runner) == nil)
    // Brought back, it is a new question whether it goes.
    tell(store, .session(SessionChange(session: MadeUp.session(invoices.rawValue))), at: 44)
    #expect(window.shown(acts: rig.runner) == nil)
}

/// What the stream tells of the chat: that it was deleted, or that it is there again.
@MainActor private func tell(_ store: Store, _ change: Change, at pos: Int) {
    _ = store.applyChanges(
        WatchChangesParams(
            pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: [change]))
}

private let gone = Change.sessionDeleted(SessionDeleted(session: invoices))

/// The question about a chat, on a store that holds it.
@MainActor private func askedAboutAChat(
    _ rig: ActRig
) -> (window: DeletionAsked, store: Store, chat: ChatDelete) {
    let store = Store()
    // Something is saved in it: a chat with nothing saved can't be deleted yet.
    let shown = MadeUp.session(invoices.rawValue, with: ["newest_pos": .int(42)])
    store.applyRead(SessionListReturns(sessions: [shown], atPos: 42))
    let window = DeletionAsked.of(Navigation(), local: [:])
    let chat = ChatDelete(of: shown, in: store, acts: rig.runner)
    window.ask(chat, acts: rig.runner)
    return (window, store, chat)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChatBroughtBackIsNotAskedAboutAgain() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let (window, store, chat) = askedAboutAChat(rig)
    let pressed = Task { await chat.delete() }
    let line = await sentCall(farEnd)
    // The stream says that the chat is gone before the answer comes. The question
    // stays to hear the answer, which closes it.
    tell(store, gone, at: 43)
    #expect(window.shown(acts: rig.runner) != nil)
    await farEnd.write(resultLine(callNumber(line), SessionDeleteReturns(events: 3, atPos: 43)))
    await pressed.value
    #expect(window.shown(acts: rig.runner) != nil)
    window.came(to: chat.state, navigation: Navigation())
    #expect(window.shown(acts: rig.runner) == nil)
    tell(store, .session(SessionChange(session: MadeUp.session(invoices.rawValue))), at: 44)
    #expect(store.sessions[invoices] != nil)
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChatThatWentWithNoAnswerIsNotAskedAboutOnceItIsBack() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let (window, store, chat) = askedAboutAChat(rig)
    let pressed = Task { await chat.delete() }
    _ = await sentCall(farEnd)
    tell(store, gone, at: 43)
    await farEnd.close()
    await pressed.value
    #expect(chat.state == .notConfirmed)
    #expect(window.shown(acts: rig.runner) == nil)
    tell(store, .session(SessionChange(session: MadeUp.session(invoices.rawValue))), at: 44)
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test func aChatGoneWhileTheTrialCopyWasShownIsNotAskedAboutOnceItIsBack() {
    let rig = ActRig()
    let (window, store, _) = askedAboutAChat(rig)
    tell(store, gone, at: 43)
    #expect(window.shown(acts: nil) == nil)
    tell(store, .session(SessionChange(session: MadeUp.session(invoices.rawValue))), at: 44)
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test func aPicturesFixtureAsksOnceItsChatIsThere() {
    let rig = ActRig()
    let store = Store()
    let window = DeletionAsked.of(
        Navigation(), local: ["deleting.chat": .string("ses_made_up_1")])
    window.askSeeded(acts: rig.runner, in: store)
    #expect(window.shown(acts: rig.runner) == nil)
    store.applyRead(
        SessionListReturns(sessions: [MadeUp.session(invoices.rawValue)], atPos: 42))
    window.askSeeded(acts: rig.runner, in: store)
    #expect(window.shown(acts: rig.runner)?.thing == .chat(invoices))
    // Once closed it stays closed.
    window.cancel()
    window.askSeeded(acts: rig.runner, in: store)
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test func aPicturesFixtureAsksAboutSeveralOnceAllAreThere() {
    let rig = ActRig()
    let store = Store()
    let window = DeletionAsked.of(
        Navigation(),
        local: [
            "deleting.every_chat": .array([.string("ses_made_up_1"), .string("ses_made_up_2")])
        ]
    )
    let both = ["ses_made_up_1", "ses_made_up_2"].map { MadeUp.session($0) }
    store.applyRead(SessionListReturns(sessions: [both[0]], atPos: 42))
    window.askSeeded(acts: rig.runner, in: store)
    #expect(window.shown(acts: rig.runner) == nil)
    store.applyRead(SessionListReturns(sessions: both, atPos: 43))
    window.askSeeded(acts: rig.runner, in: store)
    #expect(window.shown(acts: rig.runner)?.thing == .chats(2, .all, staying: 0))
}

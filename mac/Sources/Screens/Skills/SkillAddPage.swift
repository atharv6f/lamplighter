// The page "Add a skill": the three ways, the field for a link, and a skill
// someone else wrote as it was read. That one shows what it can reach before
// what it says, and nothing of it is added before a press on "Add". One that
// asks for something no skill may shows the line instead, and has no "Add".

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers
import Words

/// The page that adds a skill.
struct SkillAddPage: View {
    let context: ScreenContext
    @State private var adding: SkillAdding
    @State private var choosing = false

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .addSkill) { _, _, context in
        AnyView(SkillAddPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _adding = State(
            initialValue: SkillAdding(acts: context.acts, at: skillsLocalPlace(context.local)))
    }

    var body: some View {
        PlacePage(title, back: { back }) {
            switch adding.place {
            case .ways: ways
            case .link: SkillLinkField(adding: adding)
            case .read(let skill):
                SkillReadSheet(skill: SkillReadShown(skill), adding: adding, zone: context.zone)
                    // Another skill read starts folded again.
                    .id(skill.found)
            case .refused(let refused): SkillRefusedSheet(refused: refused, adding: adding)
            }
        }
        .fileImporter(isPresented: $choosing, allowedContentTypes: [.data]) { chosen in
            guard case .success(let file) = chosen else { return }
            Task {
                guard let picked = await readFiles([file]).first else { return }
                await adding.look(at: picked)
            }
        }
        .onChange(of: adding.add?.state == .done) { _, isDone in
            if isDone, let answer = adding.add?.result { open(answer.skill.name) }
        }
        .onDisappear { adding.add?.leave() }
    }

    private var title: AppWords {
        if case .refused = adding.place { SkillsWords.cantBeAdded } else { SkillsWords.newSkill }
    }

    /// Back to the page before, or from a link or a skill read to the ways.
    @ViewBuilder private var back: some View {
        if adding.place == .ways {
            SkillsBack(words: SkillsWords.skills, route: .skills, navigation: context.navigation)
        } else {
            BackLink(SkillsWords.newSkill, action: adding.startOver)
        }
    }

    private var ways: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            SkillWayRow(icon: .edit, title: SkillsWords.sayIt, detail: SkillsWords.sayItDetail) {
                context.navigation.openHome(writing: SkillsWords.newSkillIs)
            }
            SkillWayRow(
                icon: .link, title: SkillsWords.pasteALink, detail: SkillsWords.pasteALinkDetail,
                action: adding.pasteALink)
            SkillWayRow(
                icon: .readText, title: SkillsWords.pickAFile, detail: SkillsWords.pickAFileDetail
            ) { choosing = true }
            .disabled(adding.isLooking)
            SkillLookLines(adding: adding)
        }
        .off(context.acts == nil ? ActWords.notRunning : nil)
    }

    /// The skill's own page, with the list behind it: "Back" from a skill
    /// just added leads to the skills, not to this page.
    private func open(_ skill: SkillName) {
        context.navigation.openTop(.skills)
        context.navigation.open(.skill(skill))
    }
}

/// One way to add a skill, pressed anywhere.
private struct SkillWayRow: View {
    let icon: Icon
    let title: AppWords
    let detail: AppWords
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.cards) {
                Tile(icon)
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(title, .partTitle)
                    Phrase(detail, .note)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}

/// The field for a link, and "Look".
private struct SkillLinkField: View {
    @Bindable var adding: SkillAdding

    var body: some View {
        LabelledPart(SkillsWords.link) {
            HStack(spacing: Space.blocks) {
                TextField(text: $adding.link, prompt: Text(verbatim: "")) {
                    Text(verbatim: SkillsWords.link.text)
                }
                .accessibilityLabel(Text(verbatim: SkillsWords.link.text))
                .fieldLook()
                .takesTheKeysAsItOpens()
                .emptyWords(SkillsWords.linkPrompt, isEmpty: adding.link.isEmpty)
                .onSubmit(look)
                ActButton(
                    SkillsWords.look, kind: .ink, state: adding.isLooking ? .sending : .ready,
                    action: look
                )
                .disabled(!adding.mayLook)
            }
            Phrase(SkillsWords.linkNote, .note)
        }
        SkillLookLines(adding: adding)
    }

    private func look() {
        Task { await adding.lookAtLink() }
    }
}

/// While a link or a file is read, and why a look came to nothing.
private struct SkillLookLines: View {
    let adding: SkillAdding

    var body: some View {
        if adding.isLooking {
            Phrase(SkillsWords.reading, .note)
        } else if let problem = adding.problem {
            if let words = problem.words {
                Phrase(words, .skillsProblem)
            } else if case .said(let why) = problem {
                MarkedTextView(why, role: .skillsProblem, outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// A skill someone else wrote, read and not added yet.
private struct SkillReadSheet: View {
    let skill: SkillReadShown
    let adding: SkillAdding
    let zone: DrawingZone
    @State private var showsAll = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(skill.name, role: .skillName)
                SkillOriginLine(outside: skill.outside)
            }
            SkillReachView(outside: skill.outside)
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(SkillsWords.whatItSays, .partTitle)
                if showsAll {
                    SkillWholeTexts(text: skill.text, files: skill.files)
                } else {
                    MarkedTextView(
                        skill.start, role: .skillBody, outsideLabel: SkillsWords.someoneElseWrote)
                    if skill.isStart { Phrase(SkillsWords.onlyTheStart, .note) }
                }
            }
            buttons
            if let add = adding.add {
                PageActAfter(control: add, zone: zone, pressAgain: nil)
            }
        }
        .onWhiteSheet()
    }

    private var buttons: some View {
        HStack(spacing: Space.blocks) {
            ActButton(SkillsWords.add, kind: .ink, state: skillsButtonState(adding.add)) {
                Task { await adding.pressAdd() }
            }
            .off(adding.add == nil ? ActWords.notRunning : nil)
            if skill.hasMore {
                Button(action: { showsAll.toggle() }) {
                    Text(
                        verbatim: (showsAll ? SkillsWords.showLess : SkillsWords.readAllOfIt).text)
                }
                .buttonStyle(.canvas(.line))
            }
            Spacer(minLength: 0)
            Button(action: adding.startOver) { Text(verbatim: SkillsWords.notNow.text) }
                .buttonStyle(.canvas(.line))
        }
    }
}

/// A skill that is refused: what it asks for, and the line that asks it.
private struct SkillRefusedSheet: View {
    let refused: RefusedSkill
    let adding: SkillAdding

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            ShownValueView(SkillsWords.unsafe.shown(refused.why), role: .skillBody)
            VStack(alignment: .leading, spacing: Space.related) {
                HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
                    Phrase(SkillsWords.theLineIn, .note)
                    Text(MarkedTextView.drawn(refused.file)).role(.exact)
                }
                MarkedTextView(
                    refused.line, role: .exact, outsideLabel: SkillsWords.someoneElseWrote)
            }
            Phrase(SkillsWords.nothingKept, .note)
            Button(action: adding.startOver) { Text(verbatim: SkillsWords.tryAnother.text) }
                .buttonStyle(.canvas(.line))
        }
        .onWhiteSheet()
    }
}

/// Where a fixture opens the page, for what only the view holds: at the field
/// for a link, or at a skill as the service read it.
private func skillsLocalPlace(_ local: [String: Json]) -> SkillAddingPlace {
    if local["skills.pasting"] == .bool(true) { return .link }
    if let found: FoundSkill = record(local["skills.read"]) { return .read(found) }
    if let refused: RefusedSkill = record(local["skills.refused"]) { return .refused(refused) }
    return .ways
}

private func record<Record: Decodable>(_ value: Json?) -> Record? {
    guard let value, let data = try? JSONEncoder().encode(value) else { return nil }
    return try? JSONDecoder().decode(Record.self, from: data)
}

extension TextRole {
    /// Why a link or a file could not be read.
    fileprivate static let skillsProblem = TextRole(.body, Palette.failInk)
}

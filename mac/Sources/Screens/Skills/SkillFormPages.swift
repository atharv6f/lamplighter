// The form for a skill written by hand, and its two pages: editing a skill in
// use, and writing a new one. Saving and removing are presses: the owner's
// own words are not outside text, and the earlier text is kept.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of an edit: the skill's form under "Edit" and its name.
struct SkillEditPage: View {
    let form: SkillForm
    let context: ScreenContext
    /// Takes the mark the save answered with.
    let saved: (Rev) -> Void
    let removed: () -> Void
    let cancel: () -> Void
    @State private var askingToRemove: Bool

    init(
        form: SkillForm, context: ScreenContext, saved: @escaping (Rev) -> Void,
        removed: @escaping () -> Void, cancel: @escaping () -> Void
    ) {
        self.form = form
        self.context = context
        self.saved = saved
        self.removed = removed
        self.cancel = cancel
        _askingToRemove = State(initialValue: context.local["skills.removing"] == .bool(true))
    }

    /// What stops when the skill goes, or nil when no job works by it.
    private var stops: JobsLine? {
        jobsStopWithout(
            skill: SkillName(rawValue: form.name),
            in: context.source.loader.state(Calls.jobList, JobListParams()))
    }

    var body: some View {
        PlacePage(
            title: {
                HStack(spacing: 0) {
                    PageTitle(SkillsWords.editTitle)
                    RecordTextView(skillName(SkillName(rawValue: form.name)), role: .pageTitle)
                }
            },
            back: {
                SkillsBack(
                    words: SkillsWords.skills, route: .skills, navigation: context.navigation)
            }
        ) {
            SkillFormView(
                form: form, foot: SkillsWords.editFoot, zone: context.zone, saved: saved,
                cancel: cancel,
                askToRemove: {
                    // The text is kept and can be put back, so the page asks
                    // only when a job would stop with it.
                    if stops == nil { remove() } else { askingToRemove = true }
                }, removed: removed)
        }
        .overlay {
            if askingToRemove, let stops {
                RemoveSkillQuestion(
                    name: SkillName(rawValue: form.name), stops: stops, isAsked: $askingToRemove,
                    remove: remove)
            }
        }
        .onDisappear {
            form.save?.leave()
            form.remove?.leave()
        }
    }

    private func remove() {
        askingToRemove = false
        Task { await form.pressRemove() }
    }
}

/// "Remove Invoice names?", with the jobs that won't run without it.
private struct RemoveSkillQuestion: View {
    let name: SkillName
    let stops: JobsLine
    @Binding var isAsked: Bool
    let remove: () -> Void

    var body: some View {
        PageQuestion {
            isAsked = false
        } title: {
            JobsLineView(
                JobsLine(SkillsWords.remove + " ") + JobsLine([.record(skillName(name))]) + "?",
                role: .askTitle)
        } line: {
            JobsLineView(stops, role: .askWhy)
        } actions: {
            Button {
                isAsked = false
            } label: {
                Text(verbatim: SkillsWords.keepIt.text)
            }
            .buttonStyle(.canvas(.line))
            Button(action: remove) { Text(verbatim: SkillsWords.remove.text) }
                .buttonStyle(.canvas(.remove))
        }
    }
}

/// The page of a new skill written by hand. Once saved, its own page opens.
struct SkillWritePage: View {
    let context: ScreenContext
    @State private var form: SkillForm

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .newSkill) { _, _, context in
        AnyView(SkillWritePage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _form = State(initialValue: SkillForm(writingWith: context.acts))
    }

    var body: some View {
        let navigation = context.navigation
        PlacePage(
            SkillsWords.writeTitle,
            back: { SkillsBack(words: SkillsWords.skills, route: .skills, navigation: navigation) }
        ) {
            SkillFormView(
                form: form, foot: SkillsWords.writeFoot, zone: context.zone,
                saved: { _ in navigation.open(.skill(SkillName(rawValue: form.name))) },
                cancel: { navigation.canGoBack ? navigation.back() : navigation.openTop(.skills) },
                askToRemove: {}, removed: {})
        }
        .onDisappear { form.save?.leave() }
    }
}

/// The form's fields, the count of characters the owner cannot see, and its
/// presses with the lines after each act.
private struct SkillFormView: View {
    @Bindable var form: SkillForm
    let foot: AppWords
    let zone: DrawingZone
    let saved: (Rev) -> Void
    let cancel: () -> Void
    /// What "Remove this skill" does. The page around the form asks first when
    /// a job would stop.
    let askToRemove: () -> Void
    let removed: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            nameField
            LabelledPart(SkillsWords.description) {
                TextField(text: $form.description, prompt: Text(verbatim: "")) {
                    Text(verbatim: SkillsWords.description.text)
                }
                .accessibilityLabel(Text(verbatim: SkillsWords.description.text))
                .fieldLook()
                .emptyWords(SkillsWords.descriptionPrompt, isEmpty: form.description.isEmpty)
                .skillsMarked(form.descriptionNote)
            }
            LabelledPart(SkillsWords.instructions) {
                TextEditor(text: $form.instructions)
                    .textAreaLook(lines: 9)
                    .skillsEmptyAreaWords(
                        SkillsWords.instructionsPrompt, isEmpty: form.instructions.isEmpty
                    )
                    .accessibilityLabel(Text(verbatim: SkillsWords.instructions.text))
            }
            if form.unseenCount > 0 {
                HStack(spacing: Space.blocks) {
                    Phrase(SkillsWords.unseen(form.unseenCount), .note)
                    TextLink(SkillsWords.removeThem) { form.removeUnseen() }
                }
            }
        }
        VStack(alignment: .leading, spacing: Space.inCard) {
            HStack(spacing: Space.blocks) {
                // Drawn for the reader too, off, so the form keeps its shape.
                ActButton(
                    SkillsWords.save, kind: .ink, state: skillsButtonState(form.save),
                    action: pressSave
                )
                .off(form.whySaveIsOff)
                Button(action: cancel) { Text(verbatim: SkillsWords.cancel.text) }
                    .buttonStyle(.canvas(.line))
                Spacer(minLength: 0)
                // Only a skill that is saved can be removed.
                if form.nameIsFixed {
                    ActButton(
                        SkillsWords.removeSkill, kind: .line,
                        state: skillsButtonState(form.remove), action: askToRemove
                    )
                    .off(form.whyRemoveIsOff)
                }
            }
            // Why Save takes no press, so a grey button is not a riddle.
            if form.save != nil, let why = form.saveIsOffBecause {
                Phrase(why, .note)
            }
            Phrase(foot, .note)
            if let save = form.save {
                SkillsActAfter(control: save, zone: zone, pressAgain: pressSave)
            }
            if let remove = form.remove {
                SkillsActAfter(control: remove, zone: zone, pressAgain: pressRemove)
            }
        }
        // Each act is done however it got there: at once, after its card,
        // or by "Try again". Only then does the page move on.
        .onChange(of: form.save?.state == .done) { _, isDone in
            if isDone, let answer = form.save?.result { saved(answer.skill.skillRev) }
        }
        .onChange(of: form.remove?.state == .done) { _, isDone in
            if isDone { removed() }
        }
    }

    @ViewBuilder private var nameField: some View {
        LabelledPart(SkillsWords.name) {
            if form.nameIsFixed {
                RecordTextView(RecordText(form.name), role: .itemTitle)
                Phrase(SkillsWords.nameStays, .note)
            } else {
                TextField(text: $form.name, prompt: Text(verbatim: "")) {
                    Text(verbatim: SkillsWords.name.text)
                }
                .accessibilityLabel(Text(verbatim: SkillsWords.name.text))
                .fieldLook()
                .takesTheKeysAsItOpens()
                .emptyWords(SkillsWords.namePrompt, isEmpty: form.name.isEmpty)
                .skillsMarked(form.nameNote)
            }
        }
    }

    private func pressSave() {
        Task { await form.pressSave() }
    }

    private func pressRemove() {
        Task { await form.pressRemove() }
    }
}

extension View {
    /// The field with its note under it: the rule in the quiet ink, or what
    /// is wrong in the ink of a failure, with the field's border in it too,
    /// so a wrong field is seen without reading every note.
    fileprivate func skillsMarked(_ note: SkillFieldNote) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            overlay {
                if note.isWrong {
                    RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.fail)
                }
            }
            Phrase(note.words, note.isWrong ? skillsWrongNote : .note)
        }
        .accessibilityElement(children: .contain)
    }

    /// The words in the empty instructions box, at its first line, in the
    /// quiet ink of an empty field's words.
    fileprivate func skillsEmptyAreaWords(_ words: AppWords, isEmpty: Bool) -> some View {
        overlay(alignment: .topLeading) {
            if isEmpty {
                Text(verbatim: words.text)
                    .textStyle(.body)
                    .foregroundStyle(Palette.ink3)
                    // The text view sets its first character in from the box's
                    // own padding by its line's margin.
                    .padding(.vertical, Space.blocks)
                    .padding(.horizontal, Space.inCard + skillsTextViewMargin)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }
}

/// A note that says what is wrong with a field.
private let skillsWrongNote = TextRole(.body, Palette.failInk)

/// How far a text view sets its first character in from its own edge, as
/// AppKit's line margin does by default.
private let skillsTextViewMargin: CGFloat = 5

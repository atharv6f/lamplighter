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

    var body: some View {
        PlacePage(
            title: {
                HStack(spacing: 0) {
                    PageTitle(SkillsWords.editTitle)
                    RecordTextView(RecordText(form.name), role: .pageTitle)
                }
            },
            back: {
                SkillsBack(
                    words: SkillsWords.skills, route: .skills, navigation: context.navigation)
            }
        ) {
            SkillFormView(
                form: form, foot: SkillsWords.editFoot, zone: context.zone, saved: saved,
                cancel: cancel, removed: removed)
        }
        .onDisappear {
            form.save?.leave()
            form.remove?.leave()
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
                removed: {})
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
    let removed: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            nameField
            LabelledPart(SkillsWords.description) {
                TextField(text: $form.description, prompt: Text(verbatim: "")) {
                    Text(verbatim: SkillsWords.description.text)
                }
                .fieldLook()
                .modifier(
                    SkillsEmptyWords(
                        words: SkillsWords.descriptionPrompt, isEmpty: form.description.isEmpty))
                // The rule until something is typed, then what breaks it.
                Phrase(
                    form.description.isEmpty
                        ? SkillsWords.descriptionRule
                        : form.descriptionProblem ?? SkillsWords.descriptionRule, .note)
            }
            LabelledPart(SkillsWords.instructions) {
                TextEditor(text: $form.instructions)
                    .textAreaLook(lines: 9)
                    .accessibilityLabel(Text(verbatim: SkillsWords.instructions.text))
            }
            if form.unseenCount > 0 {
                HStack(spacing: 12) {
                    Phrase(SkillsWords.unseen(form.unseenCount), .note)
                    TextLink(SkillsWords.removeThem) { form.removeUnseen() }
                }
            }
        }
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                // Drawn for the reader too, off, so the form keeps its shape.
                ActButton(
                    SkillsWords.save, kind: .ink, state: skillsButtonState(form.save),
                    action: pressSave
                )
                .disabled(form.save == nil || !form.maySave)
                Button(action: cancel) { Text(verbatim: SkillsWords.cancel.text) }
                    .buttonStyle(.canvas(.line))
                Spacer(minLength: 0)
                // Only a skill that is saved can be removed.
                if form.nameIsFixed {
                    ActButton(
                        SkillsWords.removeSkill, kind: .line,
                        state: skillsButtonState(form.remove), action: pressRemove
                    )
                    .disabled(form.remove == nil)
                }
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
                .fieldLook()
                .modifier(
                    SkillsEmptyWords(words: SkillsWords.namePrompt, isEmpty: form.name.isEmpty))
                Phrase(
                    form.name.isEmpty
                        ? SkillsWords.nameRule : form.nameProblem ?? SkillsWords.nameRule,
                    .note)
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

/// The words in an empty field, quieter than what the owner types, so an
/// empty field does not look filled in. Drawn over the field, since the
/// field's own prompt takes the ink of typed text.
private struct SkillsEmptyWords: ViewModifier {
    let words: AppWords
    let isEmpty: Bool

    func body(content: Content) -> some View {
        content.overlay(alignment: .leading) {
            if isEmpty {
                Text(verbatim: words.text)
                    .textStyle(.ui(.size14Half, line: .line22))
                    .foregroundStyle(Palette.ink3)
                    .padding(.horizontal, 14)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }
}

// What a page shows of a skill someone else wrote: where it came from, what
// it can reach, and its texts. The same parts stand on the page that adds one
// and on its own page after. Every word of its author is either led by the
// app's own words or inside the box for outside text.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "From github.com/open-skills, by Lena Park", on one line of the page.
struct SkillOriginLine: View {
    let outside: SkillFromOutside

    var body: some View {
        Text(line).role(.note).textSelection(.enabled)
    }

    private var line: AttributedString {
        let from =
            AttributedString(SkillsWords.from.text + " ") + MarkedTextView.drawn(outside.cameFrom)
        guard let author = outside.writtenBy else { return from }
        return from + AttributedString(", " + SkillsWords.by.text + " ")
            + MarkedTextView.drawn(author)
    }
}

/// "What it can reach": what any such skill can, the websites this one names,
/// what is left out of it, and the line every chat is given about it.
struct SkillReachView: View {
    let outside: SkillFromOutside

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(SkillsWords.whatItCanReach, .partTitle)
            Phrase(SkillsWords.reaches, .skillBody)
            if outside.websites.isEmpty {
                Phrase(SkillsWords.namesNoWebsite, .skillBody)
            } else {
                named(SkillsWords.namesWebsites, outside.websites)
            }
            if !outside.installs.isEmpty { installs }
            if !outside.leftOut.isEmpty { named(SkillsWords.leftOut, outside.leftOut) }
            Phrase(SkillsWords.toldEveryChat, .skillBody)
            MarkedTextView(
                outside.toldEveryChat, role: .skillBody,
                outsideLabel: SkillsWords.someoneElseWrote)
        }
    }

    /// Each line that has something installed, under the name of its file.
    private var installs: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(SkillsWords.asksToInstall, .skillBody)
            ForEach(Array(outside.installs.enumerated()), id: \.offset) { _, install in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
                        Phrase(SkillsWords.theLineIn, .note)
                        Text(MarkedTextView.drawn(install.file)).role(.exact)
                    }
                    MarkedTextView(inBox: install.line, role: .exact)
                }
                .padding(.leading, Space.inCard)
            }
        }
    }

    /// The app's words, then the names, each on a line of its own, so that no
    /// name can be read as a part of the app's sentence.
    private func named(_ words: AppWords, _ names: [MarkedText]) -> some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(words, .skillBody)
            ForEach(Array(names.enumerated()), id: \.offset) { _, name in
                MarkedTextView(inBox: name, role: .exact)
                    .padding(.leading, Space.inCard)
            }
        }
    }
}

/// Every text of a skill exactly as it is, each under its file's name.
struct SkillWholeTexts: View {
    let text: MarkedText?
    let files: [SkillFile]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if let text { whole(text) }
            ForEach(files, id: \.name) { file in
                VStack(alignment: .leading, spacing: Space.related) {
                    RecordTextView(RecordText(file.name, look: .mono), role: .itemTitle)
                    whole(file.text)
                }
            }
        }
    }

    private func whole(_ text: MarkedText) -> some View {
        MarkedTextView(text, role: .exact, outsideLabel: SkillsWords.someoneElseWrote)
    }
}

extension TextRole {
    /// The words of a skill's sheet.
    static let skillBody = TextRole(.reading, Palette.ink)
    /// A skill's name at the head of its sheet.
    static let skillName = TextRole(.title, Palette.ink, heading: true)
}

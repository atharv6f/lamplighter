// A call's values that are written for a program, said as a person reads them: a
// file by its name and size, and a page by its title and words. Only a value that
// holds that and nothing else is said so, so nothing in it goes unseen.

import Foundation
import LinkRecords
import Words

extension MarkedText {
    /// The value in plain words, when it is one file or one page. Nil for any other.
    var inPlainWords: String? { asFile ?? asPage }

    /// The file's name and size, when the value is one file and no more.
    private var asFile: String? {
        guard case .object(let fields)? = wholeJson,
            Set(fields.keys) == ["name", "size", "sha256", "media_type"],
            case .string(let name)? = fields["name"], case .int(let size)? = fields["size"],
            case .string? = fields["sha256"], case .string? = fields["media_type"]
        else { return nil }
        return allSeen(name + ", " + sizeWords(bytes: size).text)
    }

    /// The page's title and words, when the value is one page of those and no more.
    private var asPage: String? {
        guard case .array(let pages)? = wholeJson, pages.count == 1,
            case .object(let page) = pages[0], Set(page.keys) == ["properties", "content"],
            case .object(let properties)? = page["properties"],
            Set(properties.keys) == ["title"], case .string(let title)? = properties["title"],
            case .string(let content)? = page["content"]
        else { return nil }
        return allSeen(title + "\n\n" + content)
    }

    /// The value read as JSON. Nil for one that is cut or that marks a character.
    private var wholeJson: Json? {
        guard !cut, unseen.isEmpty else { return nil }
        return try? JSONDecoder().decode(Json.self, from: Data(text.utf8))
    }
}

/// The text, when the owner can see each of its characters. JSON writes one they
/// can't see as an escape, so the marks of the value say nothing of it.
private func allSeen(_ text: String) -> String? {
    let hides = text.unicodeScalars.contains { letter in
        guard letter != "\n", letter != " " else { return false }
        return isUnseen(letter) || letter.properties.isDefaultIgnorableCodePoint
            || letter.properties.generalCategory == .spaceSeparator
    }
    return hides ? nil : text
}

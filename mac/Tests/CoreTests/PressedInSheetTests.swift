// Which part of a sheet a press is on: a cell belongs to its row, and what a
// formula fills to its column.

import LinkRecords
import Testing

@testable import Core

private let row = "p-000000000021"

private func pressed(_ part: String?, _ says: String = "", words: String = "", in version: Int = 3)
    -> PressedPart?
{
    PressedPart(
        SaidPress(part: part, label: says, words: words, before: "", after: ""),
        in: shownSheet(version: version))
}

@Test(
    arguments: [
        ("p-000000000001", "", "p-000000000001", "Lisbon <b>trip</b>", nil),
        ("p-00000000000b", "Kind", "p-00000000000b", "Kind", nil),
        // A total says what it comes to, and the column's name doesn't.
        ("p-00000000000e", "$101.30", "p-00000000000e", "Amount", "$101.30"),
        ("p-00000000000e", "Amount", "p-00000000000e", "Amount", nil),
        ("p-000000000010", "Meals $54.80", "p-000000000010", "Meals", "$54.80"),
        (row, "", row, "Pastries", nil),
        ("\(row).p-00000000000a", "Pastries", row, "Pastries", "What: Pastries"),
        ("\(row).p-00000000000e", "$54.80", row, "Pastries", "Amount: $54.80"),
        // What a formula fills is changed in its column.
        (
            "\(row).p-00000000000f", "Can't divide by zero", "p-00000000000f", "Each",
            "Pastries: Can't divide by zero"
        ),
    ] as [(String, String, String, String, String?)])
func aPressOnASheetIsOnTheSmallestPartThatHoldsIt(
    said: String, says: String, part: String, name: String, about: String?
) throws {
    let found = try #require(pressed(said, says))
    #expect(found.part.rawValue == part)
    #expect(found.label == RecordText(name))
    #expect(found.marked?.words == about)
    // What goes along is shown before it goes.
    #expect(found.shownMarked == about.map { RecordText($0) })
    #expect(found.version == 3)
    // All of what was pressed is marked, and not only the words that go along.
    #expect(found.mark == PageMark(key: "pressed", part: said, marked: nil))
}

@Test func wordsMarkedInACellGoAlongInItsPlace() throws {
    let found = try #require(pressed("\(row).p-00000000000a", words: "Past"))
    #expect(found.part.rawValue == row)
    #expect(found.marked?.words == "Past")
    #expect(found.shownMarked == RecordText("Past"))
    #expect(found.mark.words == "Past")
}

@Test(
    arguments: [
        nil, "", ".", "p-0000000000ff", "\(row).", ".p-00000000000a", "\(row).p-0000000000ff",
        "p-0000000000ff.p-00000000000a", "\(row).p-00000000000a.p-00000000000a",
    ] as [String?])
func aPartTheSheetDoesNotHaveIsNoPress(said: String?) {
    #expect(pressed(said) == nil)
}

// Pictures of the questions, modes and code area's own parts, each drawn
// alone: a push's body on its card, as "ChatCode" draws it. Every word is
// the canvas's or made up.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@Test @MainActor func questionsThePushOnItsCard() {
    let files = [
        ChangedFile(
            path: "src/dates.py", status: "modified", added: 12, removed: 3, bytes: 2_048,
            canRunCode: false, changesHowShown: false),
        ChangedFile(
            path: "src/settings.py", status: "added", added: 4, removed: 0, bytes: 310,
            canRunCode: false, changesHowShown: false),
        ChangedFile(
            path: ".github/workflows/tests.yml", status: "modified", added: 3, removed: 1,
            bytes: 640, canRunCode: true, changesHowShown: false),
        ChangedFile(
            path: "docs/diagram.png", status: "made_up_status", bytes: 48_200,
            canRunCode: false, changesHowShown: true),
    ]
    let start = """
        diff --git a/src/dates.py b/src/dates.py
        @@ -1,4 +1,6 @@
         def parse_date(text):
        -    day, month = text.split("/")
        +    first, second = text.split("/")
        +    if settings.DATE_ORDER == "month_first":
        +        month, day = first, second
        """
    let cut = MarkedText(text: start, source: .model, unseen: [], cut: true)
    let whole = MarkedText(
        text: start + "\n+    else:\n+        day, month = first, second\n"
            + "     return date(THIS_YEAR, int(month), int(day))\n",
        source: .model, unseen: [], cut: false)
    let view = whitePage {
        ExactBox {
            QuestionsPushDrawn(
                files: files, change: cut, isReading: false, cannotReadWhole: false, seeAll: {})
        }
        ExactBox {
            QuestionsPushDrawn(
                files: Array(files.prefix(1)), change: whole, isReading: false,
                cannotReadWhole: false, seeAll: {})
        }
        ExactBox {
            QuestionsPushDrawn(
                files: Array(files.prefix(1)), change: cut, isReading: false,
                cannotReadWhole: true, seeAll: {})
        }
    }
    expectPicture(of: view, width: 640, named: "Push", in: "questions")
}

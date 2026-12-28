// The small app that puts reminders in the owner's lists. macOS lets an app
// into Reminders, and the service is no app, so the service opens this one for
// each request. It shows no window. It gives nothing of any list back: only
// whether a reminder that Lamplighter added is there.

import Foundation
import ReminderDesk

@main
struct RemindersApp {
    static func main() async {
        let given = FileHandle.standardInput.readDataToEndOfFile()
        guard let request = try? JSONDecoder().decode(ReminderRequest.self, from: given) else {
            exit(1)
        }
        let said = await answer(request, lists: AppleLists())
        FileHandle.standardOutput.write(Data(said.text.utf8))
    }
}

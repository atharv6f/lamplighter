// The fake Word and Pages against their port's checks.

import PortChecks
import TestKit
import Testing

@Test func theListPassesTheDocumentAppsChecks() async {
    let list = OpenedList()
    await checkDocumentApps(list) { await list.copies[$0] }
}

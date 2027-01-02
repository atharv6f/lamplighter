// The line in the box of a page whose thing is kept on this Mac, when the chat
// that starts there has a paid model. Sending the message is the owner's yes.

import LinkRecords
import Words

extension ReadLoader {
    /// Says that the page's thing is sent to a paid model, and whose that is.
    /// Nil for one that isn't kept on this Mac, and when a new chat's model is
    /// on this Mac.
    public func sendsOut(_ thing: PageThing?) -> AccountLine? {
        guard let thing, let paid = paidModel(own: nil) else { return nil }
        switch thing {
        case .job(let id):
            let job =
                state(Calls.jobGet, JobGetParams(job: id)).answer?.job
                ?? state(Calls.jobList, JobListParams()).answer?.jobs.first { $0.id == id }
            return job?.keptHere == true ? SendingWords.thisJob(to: paid) : nil
        case .fact(let id):
            let fact = state(Calls.memoryGet, MemoryGetParams(memory: id)).answer?.fact
            return fact?.keptHere == true ? SendingWords.thisMemory(to: paid) : nil
        case .skill(let name):
            let skill = state(Calls.skillGet, SkillGetParams(name: name)).answer?.skill
            return skill?.keptHere == true ? SendingWords.thisSkill(to: paid) : nil
        }
    }
}

"""What one call of the loop gives back: a run's end, a wait, or a failure."""

from lamplighter.core.approval_step import Waiting
from lamplighter.core.hold_step import Holding
from lamplighter.core.model_wait import AwaitingModel
from lamplighter.core.run_ending import TurnEnd
from lamplighter.ports import Failure

type Paused = Waiting | Holding | AwaitingModel

# The same three, for `isinstance`.
PAUSED = (Waiting, Holding, AwaitingModel)

type Turned = TurnEnd | Paused | Failure | None

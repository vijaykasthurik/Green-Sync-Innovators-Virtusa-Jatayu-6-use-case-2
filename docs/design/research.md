# Research

## What was studied
- **Read** (designers' own writing): Linear's two redesign posts, Vercel's dashboard redesign and Geist colours, Stripe's accessible colour system, Carbon colour, Primer colour, Radix scale, Atlassian elevation, Grafana dashboard practice, Material colour roles, Bloomberg's colour-accessibility story, Our World in Data's redesign, Nielsen Norman on animation, system status and empty states, Von Restorff effect, Blueprint docs.
- **Looked at** (public home pages only, not the logged-in products): Linear, Stripe, Datadog, Grafana, Palantir, Sentry, Retool, Ramp, Mercury, Temporal, Dagster, LangSmith, Supabase, Resend, PlanetScale, TradingView.
- **Your references:** six banking landing pages from Pinterest.

Limits: I have not used Bloomberg, Palantir or Datadog from the inside. Apple's dark-mode page and one Datadog article did not load.

## Taken
| Idea | From | Here |
|---|---|---|
| Cut chrome; let alignment and density carry hierarchy | Linear | no card around everything |
| Generate theme from few inputs; limit brand hue in neutrals | Linear | neutrals near-neutral, one action colour |
| Perceptual, contrast-checked scales | Stripe | every text pair checked |
| Colour has a role, not a look; same token names in both themes | Primer, Material | `drift`, `attention`, `agree`, `action` |
| Never colour alone | Bloomberg | every state has a word and a shape |
| One thing that differs is what gets remembered | Von Restorff | only drift gets a filled block |
| Show what the system is doing | NN/g | a sentence with time since last event |
| Say why something is empty | NN/g | four distinct empty states |
| Dark elevation by surface, not shadow | Atlassian | lighter surface = higher |
| Rows follow data flow | Grafana | screens read left to right: circular, policy, rule |
| Big type, one statement, one product object | your references, Ramp, Mercury | landing page only |

## Rejected
- **Lime or violet gradients, 3D cards, phone mock-ups** from the references: they sell a consumer card. On a compliance desk, decoration competes with the finding. Their generosity and type scale carry over to the landing page.
- **Grafana-style tile walls:** the current Command Center's problem.
- **Glassmorphism on data:** blur lowers contrast. Allowed behind sign-in only.
- **three.js for the pipeline:** depth makes text harder to read, and the test is comprehension. Kept for the landing page.

## How research changed the plan
I had planned to enlarge the pipeline graph. The event stream and the status research changed that: the live view now leads with the document, a plain sentence of what just happened, and the debate. The graph becomes a thin spine.

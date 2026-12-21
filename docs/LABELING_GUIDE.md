# Labeling Guide

How to hand-label survey responses for the CivicPulse AI evaluation set. The same definitions are given to Claude in the report schema, so the model and the human labeler follow the same rules.

## How to label

For each response, record:

- **sentiment**: exactly one of `positive`, `negative`, `mixed`, `neutral`
- **topics**: 1 to 3 topics from the fixed list below (order does not matter)

Ground rules:

1. **Label blind.** Do not look at any model output for a response before labeling it.
2. **Judge only the text.** Do not infer from who might have written it or what you think they "really" meant.
3. **Read the survey's proposal first.** Sentiment is always relative to that proposal.
4. **Only label topics the response actually mentions.** Don't infer the writer's motive. For example, someone asking for replacement parking may be a shop owner, but unless they mention business, `local_economy` does not apply.
5. **Mark hard cases.** If you hesitate between two labels, pick one and add a short note. These notes help explain disagreements later.

## Sentiment: stance toward the proposal

Sentiment means **support or opposition toward the proposal in the survey**, not the respondent's mood or tone. Angry people can support a proposal, and polite people can oppose it.

| Label | Use when the respondent… |
|---|---|
| `positive` | Supports the proposal, including support with minor suggestions or small tweaks. |
| `negative` | Opposes the proposal, or wants it cancelled or replaced with something different. |
| `mixed` | Expresses both real support and real opposition, **or** supports it only on a substantial condition ("only if…"). |
| `neutral` | Takes no stance: questions, requests for information, complaints only about the process, unrelated comments. |

Deciding between close labels:

- **Minor suggestion vs. substantial condition.** "Yes, and paint the lanes green" is `positive` (the suggestion doesn't change the proposal). "Yes, but only if no parking is removed" is `mixed` (the condition would change or block the proposal as written).
- **Supports the goal, opposes the plan.** "We need safer streets, but this plan is wrong" is `negative`: the stance is toward the proposal, not the goal.
- **Sarcasm.** Label the stance actually meant: "Great, another $2M on paint" is `negative`.
- **Process-only complaints.** A complaint only about the process, with no stated view on the proposal itself, is `neutral` with topic `process_and_trust`. If the response also states a view on the proposal ("…build it already!"), label that view.

## Topics

Pick the 1–3 topics the response is **substantially about**. A passing mention does not count. Use `other` only if none of the topics fit.

| Topic | Covers |
|---|---|
| `cost_and_budget` | Spending, taxes, value for money, funding priorities |
| `safety` | Physical safety, accidents, crime, emergency access |
| `environment` | Pollution, emissions, green space, trees, noise as an environmental harm |
| `transport_and_traffic` | Congestion, parking, transit, cycling, walking, road layout |
| `accessibility_and_equity` | Disability access, fairness across neighbourhoods or groups, who benefits |
| `public_health` | Physical or mental health, air quality as a health issue, exercise |
| `housing` | Housing supply, rents, development, displacement |
| `local_economy` | Local businesses, jobs, customer access, deliveries |
| `quality_of_life` | Neighbourhood feel, convenience, amenities, everyday enjoyment |
| `process_and_trust` | Consultation, transparency, trust in the council, how the decision is made |
| `other` | Nothing above fits |

## Tricky examples

All examples refer to a proposal to add protected bike lanes on Main St, removing 40 parking spaces.

| Response | Sentiment | Topics | Why |
|---|---|---|---|
| "I'm furious the council waited this long. Build it already!" | `positive` | `process_and_trust` | Angry tone, but the stance supports the proposal. The anger is about the delay. |
| "Love the idea. Please make the lanes wide enough for cargo bikes." | `positive` | `transport_and_traffic` | A minor suggestion that doesn't change the proposal. |
| "Fine by me, but only if the 40 parking spaces are replaced nearby." | `mixed` | `transport_and_traffic` | Support with a substantial condition. Only parking is mentioned, so no `local_economy`: don't infer that the writer is a shop owner. |
| "My kids bike to school and it terrifies me. But my shop will die without parking." | `mixed` | `safety`, `local_economy` | Real support and real opposition in one response. |
| "Main St absolutely needs to be safer, but this plan is the wrong way to do it." | `negative` | `safety` | Supports the goal, opposes the proposal. |
| "Oh wonderful, another $2M spent on paint while potholes go unfixed." | `negative` | `cost_and_budget` | Sarcasm: label the meant stance. |
| "Will delivery trucks still be able to stop outside the shops?" | `neutral` | `local_economy`, `transport_and_traffic` | A question with no stance. |
| "Nobody asked us. The council decided this months ago." | `neutral` | `process_and_trust` | A complaint only about the process, with no view on the bike lanes themselves. Unlike example 1, which also complains about the council but adds "Build it already!", this states no stance on the proposal. |
| "Cleaner air and more people walking would be great for everyone's health." | `positive` | `public_health`, `environment` | Health is the main point; environment is substantial too. |
| "The library opening hours are too short." | `neutral` | `other` | Unrelated to the proposal. |

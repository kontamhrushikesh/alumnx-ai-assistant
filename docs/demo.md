# Alumnx Assistant video walkthrough

Aim for **2 minutes 30 seconds**. Record the app tab in a clean browser profile. Check that the knowledge base is imported and both job searches work before recording. Keep credentials, developer tools, private chats and the file picker off camera. The app includes a [fictional résumé](../examples/fictional-resume.docx).

## 0:00–0:35 · Choose a program

Select **Explore programs**. Expand the sources and show one supporting excerpt. Rate the answer **Happy** and reload. Ask “How much does the second one cost?”

> A learner can compare Alumnx programs, check the source and come back later. The React chat sends questions to a FastAPI service that loads the conversation for this browser. I can refer to the second program after reloading because the assistant remembers the earlier list.

## 0:35–0:55 · Show the limits

Ask “What is the refund policy?” Leave this reply unrated. Then ask “Which programs cover Python?” and open **Usage**. Expand the second question to see the model stages. Point out the timestamp next to the shared balance.

> The knowledge base doesn’t specify a refund policy, so the assistant says it can’t verify one. For this second question, Gemini ranks topic labels. The chat and source text stay on the server. Usage shows the estimated cost of each step and the remaining credit reported by Alumnx.

If all stages are local, explain that they consume zero model tokens. An unknown value means usage data or pricing is missing.

## 0:55–1:25 · Review a résumé

Start a **New chat** and send “Find AI Engineer jobs”. Point out **View opening**, then select **New chat → Review résumé → Try a fictional résumé**. Leave **Also find matching jobs** unchecked and select **Review résumé**.

> A keyword search shows current openings from Alumnx Jobs. For a closer match, I can first check what the assistant extracted. This fictional candidate has 36 months of experience, a B.Tech and 13 skills, including Python and FastAPI. The server discards the file and keeps the extracted profile in this chat.

## 1:25–2:00 · Explain a recommendation

Select **Find jobs matching my résumé**. Expand **How is fit calculated?** Point out a matched skill and a gap if shown. Use the actual listing on screen. Results change over time.

> The agent sends the professional profile to Alumnx Jobs through MCP. It removes duplicate links and ranks results locally. Skills carry 60 points, experience 25 and education 15. The score adjusts for criteria the employer left out. Skill match separately shows how many listed skills appear in the résumé.

## 2:00–2:30 · Check the feedback

Open **Analytics**. Show question categories, **Human provided** and **AI evaluated**. Expand the program conversation and one reply.

> My Happy rating counts as direct feedback. The assistant estimates sentiment for unrated replies. If I add a rating later, it replaces the estimate in these charts. I can open a conversation to see which question led to a particular answer and what each processing stage cost.

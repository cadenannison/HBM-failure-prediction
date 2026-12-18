# PANIC demo script

**Presenter:** Joe Gerard. **Length:** about 4 minutes.
**App:** https://panic-kappa.vercel.app/ (password in the [README](../../README.md)).
**Recording:** [demo video](https://drive.google.com/file/d/1GaamJooWJydZ-TbzLihbs_1L_KATh2nP/view?usp=sharing).

The words below are Joe's narration from the demo video, lightly edited for reading aloud. The demo shows two things:
PANIC fixes cheap problems by itself, and asks a person before an expensive fix.

## What is real and what is simulated

| Real | Simulated |
|---|---|
| The models, which score every snapshot on AWS | The 100 servers and their error data |
| The approval workflow, the email and the audit record | The memory repair. PANIC records the action and does not touch hardware |
| | The crash and the avoided cost, at an assumed $65K per crash |

## Before you start

1. Sign in. If a box says "A real fleet bank is waiting", click **Got it**. It can also appear during the demo. Then
   check that **Live fleet scores** says "Connected to AWS".
2. Check that the badge beside **Practice on a server fleet** says "AWS workflows enabled".
3. Click **Reset session** so every counter starts at zero.
4. Open the inbox that gets PANIC alerts in a second tab.
5. Leave the playback speed at **1h / 5s**, the default. To control the pace yourself, click **Pause**, then **Step +1h**.

## The script

### 1. Sign in (about 30 seconds)

**Do:** Open the app, enter the password and click **Continue**.

**Say:** "Today we're going to do a quick demo of PANIC. PANIC uses our machine learning pipeline to predict row, column
and bank failures in high-bandwidth memory, which saves companies a lot of money. You need to log in so our endpoints
aren't fully exposed to the open internet. The password is in our GitHub repository."

**Result:** The fleet overview opens.

### 2. Show the fleet (about 40 seconds)

**Do:** Point to **Live fleet scores**, then scroll down to **Server floor**.

**Say:** "Up here are our live fleet scores. This is our deployed model, running every hour. When nothing is flagged,
that's the best outcome, because there's nothing to worry about. Down here is the server floor, which acts as a mock
data center: racks of servers that are, in theory, running an AI training job. In real life, memory failures happen. So
this interactive demo uses synthetic data on the input side, but sends it to our real model, so it behaves the way the
model does in production."

**Result:** The latest row, column and bank scores appear beside their thresholds.

**If a part says "Alert":** replace the line about nothing being flagged with "The hourly run has flagged a few parts. Each
one scored above its threshold, so it was sent for action."

### 3. Inject a row failure (about 60 seconds)

**Do:** Click any server, choose **Row**, then click **Inject failure**.

**Say:** "I'll pick a random server and insert a row failure. This feeds in data that should lead to a row failure, so we
can see how the system responds. On the back end, we're calling our prediction endpoint, which goes to our model. The
model scores the data, and the score decides which workflow runs."

**Result:** The score passes 0.96. The tile changes to **Action taken**, and the event log says "AWS row action workflow
started · automatic audit record · simulated crash avoided".

**Say:** "There's a risk of a row problem here. For a row or a column, the system acts right away and takes it out of use.
That avoids a potential crash that could cost up to $65,000, which is where this estimated avoided cost comes from."

**Result:** **Est. avoided cost** shows $65K.

### 4. Inject a bank failure (about 60 seconds)

**Do:** Click a different server, choose **Bank**, then click **Inject failure**.

**Say:** "Now a bank. Again, it's calling the endpoint and scoring the data. A bank is a collection of rows and columns, so
it matters more, and we bring a human into the loop to make sure we make the right decision."

**Result:** The score passes 0.98. The tile changes to **Alert**, and within about 30 seconds a dialog asks "Approve
isolating this bank?"

### 5. Approve it (about 30 seconds)

**Do:** Click **Approve isolation**.

**Say:** "It's asking whether I approve isolating that bank, so it stops taking part in the training job and can't crash
the whole thing. I could keep it in service, but our model predicts it might fail, so I'll approve."

**Result:** The decision is recorded in AWS, and **Est. avoided cost** rises to $130K.

### 6. Show the email and close (about 20 seconds)

**Do:** Switch to the inbox and open the newest PANIC alert.

**Say:** "Here's my email. When the model found the problem, it also emailed me, as the human in the loop, to ask whether I
approve or deny the action. At a very high level, that's how our system works. Thank you."

**Result:** The alert email arrived while the bank was waiting.

## Saved results

These are from a bank run on December 16 at 12:57 pm Mountain. It scored 0.981 against a threshold of 0.98.

| Step | Screenshot |
|---|---|
| The bank is flagged in the app | [01](../../screenshots/01-fleet-demo-bank-score.png) |
| The AWS workflow pauses for a person | [02](../../screenshots/02-panic-actions-waiting-approval.png) |
| The app asks for a decision | [03](../../screenshots/03-approval-waiting.png) |
| The workflow finishes after approval | [04](../../screenshots/04-panic-actions-finished.png) |
| The decision is in the audit log | [05](../../screenshots/05-dynamodb-panic-audit.png) |

## If something goes wrong

| What you see | What to do |
|---|---|
| The replay stops with a prediction error | AWS is not answering. The app never makes up a score, so play the video instead |
| The score stays below the threshold | Say that the model makes the call, then inject a failure on another server |
| No approval dialog appears | Find the request under **Pending bank approvals** and click **Review and decide** |
| A new workflow will not start | The app limits starts per hour (6 by default). Use the saved results above |

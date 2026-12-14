# Clip Finder

Paste a YouTube link. AI finds the best moments, you pick the ones you like, and the app cuts them,
adds captions and gives you vertical **9:16 clips for Reels and Shorts**.

Built by **Bhuvana Chandra Mudavath** as a small version of "long video in, promo clips out".

![The five caption styles: Classic, Bold Yellow, Karaoke, One Word Pop, Black Box](docs/caption_styles.png)

*The five caption styles, left to right: Classic, Bold Yellow, Karaoke, One Word Pop, Black Box.*

## What it does
1. **Paste a link** and choose how many clips you want (1 to 10), or leave it on **Auto** and the AI decides how many good moments the video has.
2. **Pick clips.** Each option is a complete topic with a short reason why it works. You can watch it right away.
3. **Style each clip separately.** Every clip has its own caption style, zoom, caption size and caption position, and its video shows the result live.
4. **Make.** The app cuts the clips and burns the captions in. The finished 9:16 clip appears in the same card, with a Download button.

Your last choices are remembered, so you don't set them again next time. Everything runs in the website.

## How it works
- The video's transcript is read with `youtube-transcript-api` (Hindi and other languages work too).
- The timestamped transcript goes to Google's **Gemini** model, which returns clips that each cover one complete topic and end on a finished sentence.
- Only the chosen parts are downloaded with `yt-dlp`. If YouTube refuses a partial download, the full video is downloaded once and cut locally with `ffmpeg`.
- For captions, Gemini **listens to the clip's audio in 25-second pieces** and writes each line with timings, in English letters (so Hindi or Telugu speech is written like "kaise ho aap"). Each piece is moved to its place in the clip.
- Captions are drawn with `ffmpeg` as ASS subtitles in 5 styles. A matching live preview in the website uses WebVTT subtitles in the browser.
- Slow work (downloads, listening, rendering) runs several clips at once.

## What I learned, and where the AI got it wrong
- **Whisper didn't work for me.** I first tried a local speech model for captions, but it did not give me usable captions. The failed attempt is kept in `experiments/`. Letting Gemini listen to the audio worked much better.
- **Auto-captions stop mid-sentence,** so the model sometimes ended a clip in the wrong place. Telling it to extend to the end of the sentence, and snapping clip times to real transcript lines, fixed most of this.
- **Gemini's caption timings drifted on longer clips.** On an 88-second clip, caption lines after about a minute ran past the end of the video. I found it by reading the caption times back, and fixed it by letting Gemini listen in 25-second pieces. After the fix, the last caption ended at 88.3 s on an 88.4 s clip.
- **"Server busy" errors (503).** Gemini sometimes refuses when it is busy. I added a retry that waits longer each time (5, 10, 20, 40 seconds), and one more try for a clip whose captions failed.
- **Partial YouTube downloads kept failing,** so the app falls back to one full download and cuts locally. After that, every other clip is fast.
- **The AI misunderstood my idea at first.** It built a page where you upload your own video. I corrected it: you paste a link, get options, pick, and then the clip is cut and captioned.
- The model only sees words, not the picture or tone of voice, so a person still has to watch the picks.

## Run it yourself
You need Python 3.10 or newer.

```
pip install -r requirements.txt
```

Create a file named `.env` next to `app.py` with your free Gemini key (get one at https://aistudio.google.com/apikey):

```
GEMINI_API_KEY=your-key-here
```

Then start the app:

```
streamlit run app.py
```

On Windows you can also double-click `start_app.bat`. The `.env` file is ignored by git, so your key is never uploaded. Never put the key in the code.

YouTube sometimes blocks downloads from cloud servers, so this app is made to run on your own computer.

## Files
- `app.py` is the website (Streamlit).
- `youtube_clips.py` finds the clips, downloads and renders them.
- `captions.py` asks Gemini to listen and write the caption lines.
- `caption_styles.py` has the five caption styles.
- `cut.py` finds ffmpeg.

Made with Python, Streamlit, Gemini, yt-dlp and ffmpeg, with help from Claude.

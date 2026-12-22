# ElevenLabs Text-to-speech

Lets [Music Assistant](https://music-assistant.io) speak with the voices of your
[ElevenLabs](https://elevenlabs.io) account, wherever it lets you choose a text-to-speech voice.

## Set up

1. Create an API key in the developer settings of your ElevenLabs account. A restricted key needs
   access to text to speech, and read access to voices and models.
2. Add the plugin in Music Assistant and enter the key. The plugin renders one short word to check
   it, which uses a few credits.

Add the plugin again to use another account.

## Settings

| Setting | What it does |
|---|---|
| Model | The speech model for all voices. Models differ in quality, speed, languages and the credits they use. |
| Voices | The voices to offer. Leave empty to offer all voices of the account. |
| Adjust Voice Style | Uses the four settings below instead of those stored with each voice. |
| Stability | Lower sounds livelier, higher sounds steadier. Eleven v3 only knows three steps. |
| Similarity | How closely the speech keeps to the original voice. |
| Style | How much to exaggerate the voice. Not used by Eleven v4. |
| Speed | How fast the voice speaks. Not used by Eleven v4. |

## Costs and privacy

- ElevenLabs charges your account for the text it renders. The same text with the same voice and
  settings is rendered once and then reused, until it has not been used for a day.
- The text to speak is sent to ElevenLabs. Nothing is sent anywhere else.

## License

Apache 2.0

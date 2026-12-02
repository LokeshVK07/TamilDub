# Known limitations

- Live OpenAI verification and native Tamil acceptance review remain open. Automated recognition can disagree with a valid spoken phrase or miss real pronunciation errors.
- Multi-speaker dubbing uses manually entered neutral labels. Automatic diarisation, overlapping film dialogue, and background preservation across diverse soundtracks still need representative evaluation.
- The renderer keeps a fixed video-relative timeline. Cue overflow requires pace, start-time, or wording changes. It does not assume untranscribed gaps are safe.
- Long-video performance, CUDA, macOS inference, container startup, and the network deployment profile are unverified. The local app has no multi-user authentication.
- Voice settings select installed synthetic voices. The workflow has no cloning.

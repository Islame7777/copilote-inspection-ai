const { defineConfig, devices } = require('@playwright/test');
const path = require('node:path');
const { isUsablePcmWav } = require('./e2e/voice/wav');

const audioPath = path.resolve(process.env.VISTARA_QUESTION_WAV || 'data/voix/question-fissures.wav');
const hasAudio = isUsablePcmWav(audioPath);

module.exports = defineConfig({
  testDir: path.resolve(__dirname, 'e2e/voice'),
  timeout: 180_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  reporter: [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: 'http://127.0.0.1:8001',
    launchOptions: {
      args: [
        '--use-fake-device-for-media-stream',
        '--use-fake-ui-for-media-stream',
        ...(hasAudio ? [`--use-file-for-fake-audio-capture=${audioPath}`] : []),
      ],
    },
    permissions: ['camera', 'microphone'],
    headless: true,
  },
  outputDir: 'test-results/voice',
});

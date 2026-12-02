import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { dirname } from 'node:path'

test('creates, uploads, transcribes, edits, approves and deletes a local project', async ({ page }, info) => {
  const video = info.outputPath('workshop.mp4')
  mkdirSync(dirname(video), { recursive: true })
  execFileSync(process.env.FFMPEG_PATH ?? 'ffmpeg', [
    '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=teal:s=320x180:r=24:d=2',
    '-f', 'lavfi', '-i', 'sine=frequency=400:duration=2', '-c:v', 'libx264',
    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', video,
  ])
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Every video. In your language.' })).toBeVisible()
  await page.getByRole('link', { name: 'New project' }).click()
  await page.getByLabel('Project name').fill('Browser workflow')
  await page.getByLabel('Select video').setInputFiles(video)
  await page.getByRole('button', { name: 'Upload and transcribe' }).click()
  await expect(page.getByRole('heading', { name: 'Browser workflow' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Transcription progress' })).toBeVisible()
  await expect(page.getByText('Needs review', { exact: true })).toBeVisible({ timeout: 18000 })
  await page.getByRole('link', { name: 'Open transcript' }).click()
  const segment = page.getByRole('textbox', { name: 'Segment 1 English dialogue' })
  await expect(segment).toHaveValue('Hello world.')
  const player = page.getByLabel('Source video')
  await page.getByRole('button', { name: 'Play segment 1' }).click()
  await expect.poll(() => player.evaluate(video => (video as HTMLVideoElement).paused)).toBe(false)
  await expect.poll(() => player.evaluate(video => (video as HTMLVideoElement).currentTime)).toBeGreaterThanOrEqual(0.2)
  await expect.poll(() => player.evaluate(video => (video as HTMLVideoElement).paused)).toBe(true)
  await expect(page.getByRole('button', { name: 'Approve transcript' })).toBeDisabled()
  await page.getByLabel('Flagged only').check()
  await expect(segment).toBeVisible()
  await segment.fill('Hello from TamilDub.')
  await page.getByRole('link', { name: 'Project details' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Changes saved.')).toBeVisible()
  await page.reload()
  await expect(segment).toHaveValue('Hello from TamilDub.')
  await page.getByRole('button', { name: 'Mark reviewed' }).click()
  await page.getByRole('button', { name: 'Approve transcript' }).click()
  await expect(page.getByRole('button', { name: 'Approved', exact: true })).toBeDisabled()
  await expect(page.getByRole('link', { name: 'Approved JSON', exact: true })).toBeVisible()
  const downloaded = page.waitForEvent('download')
  await page.getByRole('link', { name: 'SRT', exact: true }).click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('english.srt')
  expect(await readFile((await file.path())!, 'utf8')).toContain('Hello from TamilDub.')
  await page.setViewportSize({ width: 375, height: 812 })
  const fits = await page.locator('body').evaluate(body => body.scrollWidth <= innerWidth)
  expect(fits).toBe(true)
  await page.getByRole('link', { name: 'Project details' }).click()
  await page.getByRole('button', { name: 'Delete project' }).click()
  const projectPath = new URL(page.url()).pathname
  await page.getByRole('dialog').getByRole('button', { name: 'Delete project' }).click()
  await expect(page).toHaveURL(/\/projects$/)
  expect((await page.request.get(`/api/v1${projectPath}`)).status()).toBe(404)
})

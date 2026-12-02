import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { dirname } from 'node:path'

test('resumes automatic dubbing after a review and separate spending authorisation', async ({ page }, info) => {
  const file = info.outputPath('automatic-source.mp4')
  mkdirSync(dirname(file), { recursive: true })
  execFileSync(process.env.FFMPEG_PATH ?? 'ffmpeg', [
    '-v', 'error', '-f', 'lavfi', '-i', 'color=c=teal:s=320x180:r=24:d=2',
    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', file,
  ])
  await page.goto('/projects/new')
  await page.getByLabel('Project name').fill('Automatic dubbing fixture')
  await page.getByLabel('Select video').setInputFiles(file)
  await page.getByRole('button', { name: 'Upload for automatic dubbing' }).click()
  await page.getByLabel('Quality mode').selectOption('standard')
  await page.getByLabel('Allow validated English and Tamil snapshots to continue automatically').check()
  await page.getByRole('button', { name: 'Start dubbing workflow' }).click()
  const review = page.getByRole('link', { name: 'Review English transcript' })
  await expect(review).toBeVisible({ timeout: 20_000 })
  const workflowUrl = page.url()
  await review.click()
  await page.getByRole('button', { name: 'Mark reviewed' }).click()
  await page.goto(workflowUrl)
  await page.getByRole('button', { name: 'Estimate translation cost' }).click()
  const authorise = page.getByRole('button', { name: 'Authorise Tamil translation' })
  await page.getByLabel('Maximum cost I authorise (USD)').fill('0.30')
  await page.getByLabel(/I authorise provider charges/).check()
  await expect(authorise).toBeDisabled()
  await page.getByLabel(/I agree to send English dialogue/).check()
  await authorise.click()
  await page.reload()
  const video = page.getByLabel('Automatically dubbed video')
  await expect(video).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('English source automatically authorised.')).toBeVisible()
  await expect(page.getByText('Tamil translation automatically authorised.')).toBeVisible()
  await expect(page.getByText('Automatically validated.')).toBeVisible()
  const track = await video.locator('track').getAttribute('src')
  expect(await (await page.request.get(new URL(track!, page.url()).href)).text()).toContain('வணக்கம்')
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Dubbed MP4' }).click()
  expect((await download).suggestedFilename()).toMatch(/\.mp4$/)
  await page.getByRole('link', { name: 'Project details' }).click()
  await page.getByRole('button', { name: 'Delete project', exact: true }).click()
  const projectPath = new URL(page.url()).pathname
  await page.getByRole('dialog').getByRole('button', { name: 'Delete project', exact: true }).click()
  await expect(page).toHaveURL(/\/projects$/)
  expect((await page.request.get(`/api/v1${projectPath}`)).status()).toBe(404)
})

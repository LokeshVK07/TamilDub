import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { dirname } from 'node:path'

test('authorises translation, edits and revalidates Tamil, and exports an approved dubbing script', async ({ page }, info) => {
  const video = info.outputPath('translation-source.mp4')
  mkdirSync(dirname(video), { recursive: true })
  execFileSync(process.env.FFMPEG_PATH ?? 'ffmpeg', [
    '-v', 'error', '-f', 'lavfi', '-i', 'color=c=teal:s=320x180:r=24:d=2',
    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-c:v', 'libx264',
    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', video,
  ])
  await page.goto('/projects/new')
  await page.getByLabel('Project name').fill('Tamil review fixture')
  await page.getByLabel('Select video').setInputFiles(video)
  await page.getByRole('button', { name: 'Upload and transcribe' }).click()
  await page.getByRole('link', { name: 'Open transcript' }).click()
  await page.getByRole('button', { name: 'Mark reviewed' }).click()
  await page.getByRole('button', { name: 'Approve transcript' }).click()
  await expect(page.getByRole('button', { name: 'Approved', exact: true })).toBeDisabled()
  await page.getByRole('link', { name: 'Project details' }).click()
  await page.getByRole('link', { name: 'Tamil localisation' }).click()
  await page.getByLabel('Quality mode').selectOption('standard')
  await page.getByRole('button', { name: 'Estimate translation cost' }).click()
  const allow = async (action: string) => {
    const submit = page.getByRole('button', { name: action })
    await expect(submit).toBeDisabled()
    await page.getByLabel('Maximum cost I authorise (USD)').fill('0.30')
    await page.getByLabel(/I authorise provider charges/).check()
    await expect(submit).toBeDisabled()
    await page.getByLabel(/I agree to send approved English/).check()
    await submit.click()
  }
  await allow('Queue Tamil translation')
  const tamil = page.getByRole('textbox', { name: 'Tamil cue 1' })
  await expect(tamil).toHaveValue('வணக்கம் உலகமே.')
  await tamil.fill('உலகத்தினருக்கு வணக்கம்.')
  await page.getByRole('button', { name: 'Save Tamil edit' }).click()
  await expect(page.getByText('Tamil edit saved. Revalidate it before approval.')).toBeVisible()
  await page.reload()
  await expect(tamil).toHaveValue('உலகத்தினருக்கு வணக்கம்.')
  await expect(page.getByRole('button', { name: 'Approve translation' })).toBeDisabled()
  await page.getByText('Regenerate or revalidate cues', { exact: true }).click()
  await page.getByLabel('Select cue 1').check()
  await page.getByRole('button', { name: 'Estimate revalidation' }).click()
  await allow('Queue revalidation')
  await page.getByRole('button', { name: 'Approve translation' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Dubbing script' }).click()
  const file = await download
  const script = JSON.parse(await readFile((await file.path())!, 'utf8'))
  expect(script.approval_status).toBe('approved')
  expect(script.segments[0].tamil_text).toBe('உலகத்தினருக்கு வணக்கம்.')
  expect(script.segments[0].start_ms).toBe(200)
  await page.setViewportSize({ width: 375, height: 812 })
  expect(await page.locator('body').evaluate(body => body.scrollWidth <= innerWidth)).toBeTruthy()
  await page.getByRole('link', { name: 'Tamil localisation', exact: true }).click()
  await page.getByRole('link', { name: 'Project details', exact: true }).click()
  await page.getByRole('button', { name: 'Delete project', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete project', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'No projects yet' })).toBeVisible()
})

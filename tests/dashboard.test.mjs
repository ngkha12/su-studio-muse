import { test } from 'node:test';
import assert from 'node:assert/strict';
import { series, offset, demo, totalViews, viewSeries, videoTotals, channelBoard, dailyDelta } from '../frontend/src/dashboard/analytics.js';

test('Vietnam dates across new year, including missing samples and follower losses', () => {
  const today = '2026-01-01';
  assert.equal(offset(today, -1), '2025-12-31');
  const accounts = [10, 20, 30, 40, 50].map((n) => ({
    history: [
      { day: offset(today, -7), followers: n - 4, likes: 100, posts: 4 },
      { day: offset(today, -1), followers: n + 1, likes: 100, posts: 4 },
      { day: today, followers: n, likes: 120, posts: 5 },
    ],
  }));
  const current = (lag = 0, key = 'followers') => series(accounts, today, 1, key, lag)[0].value;
  assert.equal(current(), 150);
  assert.equal(current(1), -5);
  assert.equal(current(7), 20);
  assert.equal(current(0, 'likes'), 600);
  accounts[0].history.splice(1, 1);
  assert.equal(current(1), null);
  assert.equal(current(7), 20);
  accounts[1].history.pop();
  assert.equal(current(), null);
  assert.equal(current(7), null);
});

test('five demo accounts have independent full 90 day weekly trends', () => {
  const today = '2026-02-01',
    accounts = demo(today);
  assert.equal(accounts.length, 5);
  for (const account of accounts) {
    assert.ok(series([account], today, 90, 'followers', 7).every((p) => Number.isFinite(p.value)));
  }
  const views = viewSeries(accounts, today, 30);
  assert.equal(views.length, 30);
  assert.equal(views.at(-1).value, totalViews(accounts));
  assert.equal(totalViews([{ videos: [] }]), null);
  assert.ok(viewSeries([{ videos: [] }], today, 7).every((p) => p.value === null));
  const allVideos = accounts.flatMap((a) => a.videos);
  const sum = videoTotals(allVideos);
  assert.equal(sum.view_count, totalViews(accounts));
  assert.ok(sum.like_count > 0 && sum.comment_count > 0 && sum.share_count > 0);
});

test('channelBoard sorts descending by follow and ranks diamond + top-3 like rate medals', () => {
  const today = '2026-02-01';
  const accounts = demo(today);
  const all = channelBoard(accounts, today, 0);
  assert.equal(all.length, 5);
  assert.ok(all.every((r, i) => i === 0 || all[i - 1].follow >= r.follow));
  assert.equal(all[0].isTopFollow, true);
  assert.equal(all.filter((r) => r.isTopFollow).length, 1);
  assert.deepEqual(
    all
      .map((r) => r.rateRank)
      .filter(Boolean)
      .sort(),
    [1, 2, 3],
  );
  const d7 = channelBoard(accounts, today, 7);
  assert.ok(d7.every((r, i) => i === 0 || (d7[i - 1].follow ?? -Infinity) >= (r.follow ?? -Infinity)));
});

test('dailyDelta computes real today-vs-yesterday diffs for followers, likes, views and shares', () => {
  const today = '2026-12-24';
  const accounts = [
    {
      history: [
        { day: offset(today, -1), followers: 100, likes: 500, posts: 4, views: 2000, shares: 30 },
        { day: today, followers: 112, likes: 540, posts: 4, views: 2450, shares: 41 },
      ],
    },
  ];
  assert.deepEqual(dailyDelta(accounts, today, 'followers'), { value: 12, label: 'so với hôm qua' });
  assert.deepEqual(dailyDelta(accounts, today, 'views'), { value: 450, label: 'so với hôm qua' });
  assert.deepEqual(dailyDelta(accounts, today, 'shares'), { value: 11, label: 'so với hôm qua' });
  assert.deepEqual(dailyDelta(accounts, offset(today, 1), 'views'), { value: 450, label: 'so với ngày trước' });
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { tripIdentity, votesIdentity } from '../lib/itinerary.ts';

test('trip identity follows actual selections, not history order or duplicates', () => {
  assert.equal(tripIdentity('demo-kyoto', ['a', 'b']), tripIdentity('demo-kyoto', ['b', 'a', 'a']));
  assert.notEqual(tripIdentity('demo-kyoto', ['a', 'b']), tripIdentity('demo-london', ['a', 'b']));
  assert.notEqual(tripIdentity('demo-kyoto', ['a', 'b']), tripIdentity('demo-kyoto', ['a']));
  assert.equal(tripIdentity('Q60', ['a', 'b'], 6, 'Q84'), tripIdentity('Q60', ['b', 'a'], 6, 'Q84'));
  assert.notEqual(tripIdentity('Q60', ['a'], 6, 'Q84'), tripIdentity('Q60', ['a'], 7, 'Q84'));
  assert.notEqual(tripIdentity('Q60', ['a'], 6, 'Q84'), tripIdentity('Q60', ['a'], 6, 'Q90'));
});

test('pending changes compare vote meaning rather than insertion order', () => {
  assert.equal(votesIdentity({ a: 'like', b: 'dislike' }), votesIdentity({ b: 'dislike', a: 'like' }));
  assert.notEqual(votesIdentity({ a: 'like' }), votesIdentity({ a: 'dislike' }));
  assert.notEqual(votesIdentity({ a: 'like' }), votesIdentity({}));
});

-- Historical pre-refactor snapshot only. SQL templates and midpoint values below
-- are not the corrected sorting contract. Current production behavior is verified
-- by test_clip_order_behavior.py and test_sort_query_behavior.py.
-- WP4 legacy SQL and ordering fixture.
-- Query comments below are frozen from the pre-refactor Clip.cpp call sites.
-- The executable Main table is an ordering projection for portable SQL checks;
-- Windows integration must use a full application DB copy (see the companion
-- clip-order-integration.md) because this projection omits application tables.

-- @query AddToMainTable.insert
-- |INSERT into Main (lDate, mText, lShortCut, lDontAutoDelete, CRC, bIsGroup, lParentID, QuickPasteText, clipOrder, clipGroupOrder, globalShortCut, lastPasteDate, stickyClipOrder, stickyClipGroupOrder, MoveToGroupShortCut, GlobalMoveToGroupShortCut)\s
-- |values(%lld, '%s', %d, %d, %d, %d, %d, '%s', %f, %f, %d, %lld, %f, %f, %d, %d);

-- @query ModifyMainTable.update
-- |UPDATE Main SET lShortCut = %d,\s
-- |mText = '%s',\s
-- |lParentID = %d,\s
-- |lDontAutoDelete = %d,\s
-- |QuickPasteText = '%s',\s
-- |clipOrder = %f,\s
-- |clipGroupOrder = %f,\s
-- |globalShortCut = %d,\s
-- |stickyClipOrder = %f,\s
-- |stickyClipGroupOrder = %f,\s
-- |MoveToGroupShortCut = %d,\s
-- |GlobalMoveToGroupShortCut = %d\s
-- |WHERE lID = %d;

-- @query MoveUp.group_nonsticky.first
-- |SELECT lID, clipGroupOrder FROM Main Where lParentID = %d AND stickyClipGroupOrder == -(2147483647) AND clipGroupOrder > %f ORDER BY clipGroupOrder ASC LIMIT 1
-- @query MoveUp.group_nonsticky.second
-- |SELECT lID, clipGroupOrder FROM Main Where lParentID = %d AND clipGroupOrder > %f AND stickyClipGroupOrder == -(2147483647) ORDER BY clipGroupOrder ASC LIMIT 1
-- @query MoveUp.root_nonsticky.first
-- |SELECT lID, clipOrder FROM Main Where clipOrder > %f AND stickyClipOrder == -(2147483647) ORDER BY clipOrder ASC LIMIT 1
-- @query MoveUp.root_nonsticky.second
-- |SELECT lID, clipOrder FROM Main Where clipOrder > %f AND stickyClipOrder == -(2147483647) ORDER BY clipOrder ASC LIMIT 1
-- @query MoveUp.group_sticky.first
-- |SELECT lID, stickyClipGroupOrder FROM Main Where lParentID = %d AND stickyClipGroupOrder <> -(2147483647) AND stickyClipGroupOrder > %f ORDER BY stickyClipGroupOrder ASC LIMIT 1
-- @query MoveUp.group_sticky.second
-- |SELECT lID, stickyClipGroupOrder FROM Main Where lParentID = %d AND stickyClipGroupOrder <> -(2147483647) AND stickyClipGroupOrder > %f ORDER BY stickyClipGroupOrder ASC LIMIT 1
-- @query MoveUp.root_sticky.first
-- |SELECT lID, stickyClipOrder FROM Main Where stickyClipOrder <> -(2147483647) AND stickyClipOrder > %f ORDER BY stickyClipOrder ASC LIMIT 1
-- @query MoveUp.root_sticky.second
-- |SELECT lID, stickyClipOrder FROM Main Where stickyClipOrder <> -(2147483647) AND stickyClipOrder > %f ORDER BY stickyClipOrder ASC LIMIT 1

-- @query MoveDown.group_nonsticky.first
-- |SELECT lID, clipGroupOrder FROM Main Where lParentID = %d AND clipGroupOrder < %f AND stickyClipGroupOrder = -(2147483647) ORDER BY clipGroupOrder DESC LIMIT 1
-- @query MoveDown.group_nonsticky.second
-- |SELECT lID, clipGroupOrder FROM Main Where lParentID = %d AND clipGroupOrder < %f AND stickyClipGroupOrder = -(2147483647) ORDER BY clipGroupOrder DESC LIMIT 1
-- @query MoveDown.root_nonsticky.first
-- |SELECT lID, clipOrder FROM Main Where clipOrder < %f AND stickyClipOrder = -(2147483647) ORDER BY clipOrder DESC LIMIT 1
-- @query MoveDown.root_nonsticky.second
-- |SELECT lID, clipOrder FROM Main Where clipOrder < %f AND stickyClipOrder = -(2147483647) ORDER BY clipOrder DESC LIMIT 1
-- @query MoveDown.group_sticky.first
-- |SELECT lID, stickyClipGroupOrder FROM Main Where lParentID = %d AND stickyClipGroupOrder <> -(2147483647) AND stickyClipGroupOrder < %f ORDER BY stickyClipGroupOrder DESC LIMIT 1
-- @query MoveDown.group_sticky.second
-- |SELECT lID, stickyClipGroupOrder FROM Main Where lParentID = %d AND stickyClipGroupOrder <> -(2147483647) AND stickyClipGroupOrder < %f ORDER BY stickyClipGroupOrder DESC LIMIT 1
-- @query MoveDown.root_sticky.first
-- |SELECT lID, stickyClipOrder FROM Main Where stickyClipOrder <> -(2147483647) AND stickyClipOrder < %f ORDER BY stickyClipOrder DESC LIMIT 1
-- @query MoveDown.root_sticky.second
-- |SELECT lID, stickyClipOrder FROM Main Where stickyClipOrder <> -(2147483647) AND stickyClipOrder < %f ORDER BY stickyClipOrder DESC LIMIT 1

-- @query GetNewTopSticky.root
-- |SELECT lID, stickyClipOrder, mText FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder DESC LIMIT 1
-- @query GetNewTopSticky.group
-- |SELECT lID, stickyClipGroupOrder, mText FROM Main WHERE lParentID = %d AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder DESC LIMIT 1
-- @query GetNewLastSticky.root
-- |SELECT stickyClipOrder, mText FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder LIMIT 1
-- @query GetNewLastSticky.group
-- |SELECT stickyClipGroupOrder, mText FROM Main WHERE lParentID = %d AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder LIMIT 1
-- @query GetNewOrder.root
-- |SELECT clipOrder, mText FROM Main ORDER BY clipOrder DESC LIMIT 1
-- @query GetNewOrder.group
-- |SELECT clipGroupOrder, mText FROM Main WHERE lParentID = %d ORDER BY clipGroupOrder DESC LIMIT 1
-- @query GetNewLastOrder.root
-- |SELECT clipOrder, mText FROM Main where clipOrder notnull ORDER BY clipOrder ASC LIMIT 1
-- @query GetNewLastOrder.group
-- |SELECT clipGroupOrder, mText FROM Main WHERE lParentID = %d AND clipGroupOrder notnull ORDER BY clipGroupOrder ASC LIMIT 1

-- @args AddToMainTable m_Time.GetTime(),m_Desc,m_shortCut,m_dontAutoDelete,m_CRC,m_bIsGroup,m_parentId,m_csQuickPaste,m_clipOrder,m_clipGroupOrder,m_globalShortCut,CTime::GetCurrentTime().GetTime(),m_stickyClipOrder,m_stickyClipGroupOrder,m_moveToGroupShortCut,m_globalMoveToGroupShortCut
-- @args ModifyMainTable m_shortCut,m_Desc,m_parentId,m_dontAutoDelete,m_csQuickPaste,m_clipOrder,m_clipGroupOrder,m_globalShortCut,m_stickyClipOrder,m_stickyClipGroupOrder,m_moveToGroupShortCut,m_globalMoveToGroupShortCut,m_id
-- @args MoveUp parentId,m_clipGroupOrder
-- @args MoveUp parentId,orderAbove
-- @args MoveUp m_clipOrder
-- @args MoveUp orderAbove
-- @args MoveUp parentId,m_stickyClipGroupOrder
-- @args MoveUp parentId,orderAbove
-- @args MoveUp m_stickyClipOrder
-- @args MoveUp orderAbove
-- @args MoveDown parentId,m_clipGroupOrder
-- @args MoveDown parentId,orderBelow
-- @args MoveDown m_clipOrder
-- @args MoveDown orderBelow
-- @args MoveDown parentId,m_stickyClipGroupOrder
-- @args MoveDown parentId,orderBelow
-- @args MoveDown m_stickyClipOrder
-- @args MoveDown orderBelow
-- @args GetNewTopSticky parentId
-- @args GetNewLastSticky parentId
-- @args GetNewOrder parentId
-- @args GetNewLastOrder parentId

-- These values and expected sequences characterize the old DB rows.
-- clip ID | parent | group | clipOrder | clipGroupOrder | stickyClipOrder | stickyClipGroupOrder
CREATE TABLE IF NOT EXISTS Main (
	lID INTEGER PRIMARY KEY,
	lParentID INTEGER,
	bIsGroup INTEGER,
	mText TEXT,
	clipOrder REAL,
	clipGroupOrder REAL,
	stickyClipOrder REAL,
	stickyClipGroupOrder REAL
);

INSERT INTO Main (lID, lParentID, bIsGroup, clipOrder, clipGroupOrder, stickyClipOrder, stickyClipGroupOrder) VALUES
	(1,  -1, 0, 190, 190, -2147483647, -2147483647),
	(2,  -1, 0, 170, 170, -2147483647, -2147483647),
	(3,  -1, 0, 150, 150, -2147483647, -2147483647),
	(4,  -1, 0, 130, 130, -2147483647, -2147483647),
	(5,  -1, 0, 110, 110, -2147483647, -2147483647),
	(11, -1, 0, 100, 100, 9, -2147483647),
	(12, -1, 0,  99,  99, 7, -2147483647),
	(13, -1, 0,  98,  98, 5, -2147483647),
	(14, -1, 0,  97,  97, 3, -2147483647),
	(15, -1, 0,  96,  96, 1, -2147483647),
	(21, 10, 0, 180,  80, -2147483647, -2147483647),
	(22, 10, 0, 160,  60, -2147483647, -2147483647),
	(23, 10, 0, 140,  40, -2147483647, -2147483647),
	(24, 10, 0, 120,  20, -2147483647, -2147483647),
	(25, 10, 0, 100,   0, -2147483647, -2147483647),
	(31, 10, 0,  79,  90, -2147483647, 9),
	(32, 10, 0,  78,  89, -2147483647, 7),
	(33, 10, 0,  77,  88, -2147483647, 5),
	(34, 10, 0,  76,  87, -2147483647, 3),
	(35, 10, 0,  75,  86, -2147483647, 1),
	(41, 20, 0,  90,  80, -2147483647, -2147483647),
	(42, 20, 0,  80,  60, -2147483647, -2147483647);

-- @sequence root_nonsticky clipOrder DESC: 1,21,2,22,3,23,4,24,5,25,41,42,31,32,33,34,35
SELECT 'root_nonsticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE stickyClipOrder = -(2147483647) ORDER BY clipOrder DESC);
-- @sequence root_sticky stickyClipOrder DESC: 11,12,13,14,15
SELECT 'root_sticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder DESC);
-- @sequence group10_nonsticky clipGroupOrder DESC: 21,22,23,24,25
SELECT 'group10_nonsticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE lParentID = 10 AND stickyClipGroupOrder = -(2147483647) ORDER BY clipGroupOrder DESC);
-- @sequence group10_sticky stickyClipGroupOrder DESC: 31,32,33,34,35
SELECT 'group10_sticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE lParentID = 10 AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder DESC);

-- @getter GetNewOrder.root=191 GetNewOrder.group10=91
SELECT 'GetNewOrder.root', clipOrder + 1 FROM Main ORDER BY clipOrder DESC LIMIT 1;
SELECT 'GetNewOrder.group10', clipGroupOrder + 1 FROM Main WHERE lParentID = 10 ORDER BY clipGroupOrder DESC LIMIT 1;
-- @getter GetNewLastOrder.root=74 GetNewLastOrder.group10=-1
SELECT 'GetNewLastOrder.root', clipOrder - 1 FROM Main WHERE clipOrder notnull ORDER BY clipOrder ASC LIMIT 1;
SELECT 'GetNewLastOrder.group10', clipGroupOrder - 1 FROM Main WHERE lParentID = 10 AND clipGroupOrder notnull ORDER BY clipGroupOrder ASC LIMIT 1;
-- @getter GetNewTopSticky.root=10 GetNewTopSticky.group10=10
SELECT 'GetNewTopSticky.root', stickyClipOrder + 1 FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder DESC LIMIT 1;
SELECT 'GetNewTopSticky.group10', stickyClipGroupOrder + 1 FROM Main WHERE lParentID = 10 AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder DESC LIMIT 1;
-- @getter GetNewLastSticky.root=-1 GetNewLastSticky.group10=-1
SELECT 'GetNewLastSticky.root', CASE WHEN stickyClipOrder - 1 = 0 THEN -1 ELSE stickyClipOrder - 1 END FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder LIMIT 1;
SELECT 'GetNewLastSticky.group10', CASE WHEN stickyClipGroupOrder - 1 = 0 THEN -1 ELSE stickyClipGroupOrder - 1 END FROM Main WHERE lParentID = 10 AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder LIMIT 1;

-- @move MoveUp root_nonsticky target=2 order=170 -> clipOrder=185 ids=1,2,21,22,3,23,4,24,5,25,41,42,31,32,33,34,35
-- @move MoveDown root_nonsticky target=2 order=170 -> clipOrder=155 ids=1,21,22,2,3,23,4,24,5,25,41,42,31,32,33,34,35
-- @move MoveUp group10_nonsticky target=23 order=40 -> clipGroupOrder=70 ids=21,23,22,24,25
-- @move MoveDown group10_nonsticky target=23 order=40 -> clipGroupOrder=10 ids=21,22,24,23,25
-- @move MoveUp root_sticky target=12 order=7 -> stickyClipOrder=10 ids=12,11,13,14,15
-- @move MoveDown root_sticky target=12 order=7 -> stickyClipOrder=4 ids=11,13,12,14,15
-- @move MoveUp group10_sticky target=32 order=7 -> stickyClipGroupOrder=10 ids=32,31,33,34,35
-- @move MoveDown group10_sticky target=32 order=7 -> stickyClipGroupOrder=4 ids=31,33,32,34,35
-- @boundary root/group nonsticky and sticky: highest-order MoveUp and lowest-order MoveDown have no neighbor and leave the in-memory value unchanged.
-- @edge empty-list: no query result; ordinary getters return 0, sticky getters return 1.
-- @edge single-item: both move directions find no neighbor and preserve the current value.
-- @edge missing-target: move methods do not query target existence; ModifyMainTable affects zero rows for a missing lID.
-- @edge cross-group: group queries for parent 10 must ignore IDs 41 and 42 (parent 20); root queries intentionally have no parent predicate and can include children in the root order column.
-- @edge reordering: after updating the target row's selected order field, the corresponding ordered ID sequence must reflect the new position.

SAVEPOINT clip_order_empty;
DELETE FROM Main;
SELECT 'empty_nonsticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE stickyClipOrder = -(2147483647) ORDER BY clipOrder DESC);
ROLLBACK TO clip_order_empty;
RELEASE clip_order_empty;

SAVEPOINT clip_order_single;
DELETE FROM Main;
INSERT INTO Main (lID, lParentID, bIsGroup, clipOrder, clipGroupOrder, stickyClipOrder, stickyClipGroupOrder)
	VALUES (99, -1, 0, 1, 1, -2147483647, -2147483647);
SELECT 'single_nonsticky', group_concat(lID, ',') FROM
	(SELECT lID FROM Main WHERE stickyClipOrder = -(2147483647) ORDER BY clipOrder DESC);
ROLLBACK TO clip_order_single;
RELEASE clip_order_single;

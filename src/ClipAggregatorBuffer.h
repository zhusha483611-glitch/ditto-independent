#pragma once

// Shared buffer operations only. Clipboard formats, encoding conversion and
// ownership of Windows handles remain with the existing format aggregators.
namespace ClipAggregatorBuffer
{

template<typename CharT>
bool HasTerminator(const CharT* text, int byteCount)
{
	// A zero/negative byte count (or an incomplete wide character) cannot hold
	// a terminator. The old implementations indexed before the input here.
	if (text == nullptr || byteCount < static_cast<int>(sizeof(CharT)))
		return false;

	const int characterCount = byteCount / static_cast<int>(sizeof(CharT));
	if (text[characterCount - 1] == CharT())
		return true;

	for (int i = 0; i < characterCount; ++i)
	{
		if (text[i] == CharT())
			return true;
	}
	return false;
}

template<typename StringT, typename TextT>
void AppendSeparatedText(StringT& output, const TextT& text, int position,
	int count, const StringT& separator)
{
	output += text;
	// Use the original clip position, including empty and rejected items.
	if (position != count - 1)
		output += separator;
}

template<typename StringT, typename CharT>
bool AppendTerminatedText(StringT& output, const CharT* text, int byteCount,
	int position, int count, const StringT& separator)
{
	if (!HasTerminator(text, byteCount))
		return false;

	// Append as a C string: bytes/code units after the first NUL are ignored.
	AppendSeparatedText(output, text, position, count, separator);
	return true;
}

template<typename StringT, typename CharT>
void AppendHDropPath(StringT& output, const CharT* path)
{
	const CharT lineEnding[] = { '\r', '\n', CharT() };
	output += path;
	// Every expanded path, including the final one, has its own CRLF.
	output += lineEnding;
}

}

/**
 * Strava Club Report — OAuth callback handler (Google Apps Script Web App)
 *
 * Bind this script to your Google Sheet (Extensions > Apps Script).
 * Deploy as a Web App: Execute as "Me", Access "Anyone with the link".
 * The deployed /exec URL is your single redirect_uri for BOTH Strava apps.
 *
 * Before deploying, set these Script Properties
 * (Project Settings > Script properties):
 *   STRAVA_APP_A_CLIENT_ID
 *   STRAVA_APP_A_CLIENT_SECRET
 *   STRAVA_APP_B_CLIENT_ID
 *   STRAVA_APP_B_CLIENT_SECRET
 *
 * Build your two invite links like this (state tells this script which
 * app's secret to use when exchanging the code):
 *   https://www.strava.com/oauth/authorize?client_id=APP_A_ID&redirect_uri=YOUR_EXEC_URL&response_type=code&scope=activity:read&state=appA
 *   https://www.strava.com/oauth/authorize?client_id=APP_B_ID&redirect_uri=YOUR_EXEC_URL&response_type=code&scope=activity:read&state=appB
 */

var FRIENDS_SHEET_NAME = 'Friends';

function doGet(e) {
  var code = e.parameter.code;
  var state = e.parameter.state; // "appA" or "appB"
  var error = e.parameter.error;

  if (error) {
    return HtmlService.createHtmlOutput(
      '<p>Authorization was not completed (' + error + '). You can close this tab.</p>'
    );
  }

  if (!code || !state) {
    return HtmlService.createHtmlOutput('<p>Missing code or state. Please use the invite link you were given.</p>');
  }

  var creds = getCredentialsForState_(state);
  if (!creds) {
    return HtmlService.createHtmlOutput('<p>Unrecognized app. Please use the invite link you were given.</p>');
  }

  var tokenResponse = exchangeCodeForToken_(code, creds);
  if (!tokenResponse) {
    return HtmlService.createHtmlOutput('<p>Something went wrong connecting your Strava account. Please try again or ping the organizer.</p>');
  }

  saveFriend_(tokenResponse, state);

  var name = tokenResponse.athlete ? (tokenResponse.athlete.firstname + ' ' + tokenResponse.athlete.lastname) : '';
  return HtmlService.createHtmlOutput(
    '<p>You\'re connected' + (name ? ', ' + name : '') + '! You can close this tab.</p>'
  );
}

function getCredentialsForState_(state) {
  var props = PropertiesService.getScriptProperties();
  if (state === 'appA') {
    return {
      clientId: props.getProperty('STRAVA_APP_A_CLIENT_ID'),
      clientSecret: props.getProperty('STRAVA_APP_A_CLIENT_SECRET'),
      sourceApp: 'A'
    };
  }
  if (state === 'appB') {
    return {
      clientId: props.getProperty('STRAVA_APP_B_CLIENT_ID'),
      clientSecret: props.getProperty('STRAVA_APP_B_CLIENT_SECRET'),
      sourceApp: 'B'
    };
  }
  return null;
}

function exchangeCodeForToken_(code, creds) {
  var response = UrlFetchApp.fetch('https://www.strava.com/oauth/token', {
    method: 'post',
    payload: {
      client_id: creds.clientId,
      client_secret: creds.clientSecret,
      code: code,
      grant_type: 'authorization_code'
    },
    muteHttpExceptions: true
  });

  if (response.getResponseCode() !== 200) {
    Logger.log('Token exchange failed: ' + response.getContentText());
    return null;
  }

  var body = JSON.parse(response.getContentText());
  body.sourceApp = creds.sourceApp;
  return body;
}

function saveFriend_(tokenResponse, state) {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(FRIENDS_SHEET_NAME);
  if (!sheet) {
    sheet = SpreadsheetApp.getActiveSpreadsheet().insertSheet(FRIENDS_SHEET_NAME);
    sheet.appendRow(['athlete_id', 'first_name', 'last_name', 'refresh_token', 'source_app', 'connected_at', 'member_name']);
  }

  var athlete = tokenResponse.athlete || {};
  var athleteId = athlete.id;

  // If this athlete already connected before (re-authorized), update their
  // existing row instead of adding a duplicate.
  var data = sheet.getDataRange().getValues();
  for (var i = 1; i < data.length; i++) {
    if (String(data[i][0]) === String(athleteId)) {
      sheet.getRange(i + 1, 4).setValue(tokenResponse.refresh_token);
      sheet.getRange(i + 1, 5).setValue(tokenResponse.sourceApp);
      sheet.getRange(i + 1, 6).setValue(new Date());
      return;
    }
  }

  sheet.appendRow([
    athleteId,
    athlete.firstname || '',
    athlete.lastname || '',
    tokenResponse.refresh_token,
    tokenResponse.sourceApp,
    new Date(),
    '' // member_name: fill in manually once, matching the exact "Member Name"
       // used in the weekly tabs, so fetch_strava.py can find the right row.
  ]);
}
